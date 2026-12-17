"""Server-only Google AI Studio (Gemini) REST client; never silently substitutes a mock response."""
from __future__ import annotations

import codecs
from contextvars import ContextVar
import copy
import json
import re
import time
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.config import settings
from app.services.ai.gemini_config import DEFAULT_BASE_URL, resolve
from app.services.ai.provider import AssistantProviderError
from .billing import reserve
from .strict_json import object_json, strict_json

AGENT_BUDGET_RESERVED = ContextVar("gemini_agent_budget_reserved", default=False)
LAST_ASSISTANT_RESULT = ContextVar("last_assistant_result", default=None)

_UNSUPPORTED_SCHEMA_KEYS = frozenset({
    "$schema",
    "$id",
    "$comment",
    "$defs",
    "definitions",
    "additionalProperties",
    "unevaluatedProperties",
    "patternProperties",
    "default",
    "title",
    "examples",
    "propertyNames",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "uniqueItems",
    "multipleOf",
    "dependentRequired",
    "deprecated",
    "readOnly",
    "writeOnly",
    "contentEncoding",
    "contentMediaType",
})

_GEMINI_ALLOWED_SCHEMA_KEYS = frozenset({
    "type",
    "format",
    "description",
    "nullable",
    "enum",
    "items",
    "maxItems",
    "minItems",
    "properties",
    "required",
    "minProperties",
    "maxProperties",
    "minimum",
    "maximum",
    "minLength",
    "maxLength",
    "pattern",
})

_GEMINI_ALLOWED_FORMATS: dict[str, frozenset[str]] = {
    "string": frozenset({"enum", "date-time"}),
    "number": frozenset({"float", "double"}),
    "integer": frozenset({"int32", "int64"}),
}


class GeminiError(ValueError):
    pass


def sanitized(value, *, max_length=300) -> str:
    text = str(value or "")
    for name, secret in settings.model_dump().items():
        if any(s in name for s in ("KEY", "TOKEN", "SECRET", "DATABASE_URL", "REDIS_URL")) and isinstance(secret, str) and len(secret) >= 6:
            text = text.replace(secret, "[REDACTED]")
    text = re.sub(r"(?i)(?:bearer|x-goog-api-key)\s*[:=]?\s*\S+", "[REDACTED]", text)
    text = re.sub(r"\b(?:AQ\.[A-Za-z0-9_.-]{16,}|AIza[0-9A-Za-z_-]{16,}|v1\.[A-Za-z0-9_.-]{20,}|sk-[A-Za-z0-9_-]{8,})", "[REDACTED]", text)
    text = re.sub(r"https?://[^\s/@]+:[^\s/@]+@", "https://[REDACTED]@", text)
    return " ".join(text.split())[:max_length]


def assistant_diagnostics(model=None) -> dict:
    try:
        config = resolve(model=model)
        base = urlsplit(config.base_url)
        configured_model = config.model
    except ValueError:
        base = urlsplit("")
        configured_model = ""
    return {
        "configuredModel": sanitized(configured_model),
        "baseHost": base.hostname,
        "basePath": base.path,
        "httpStatus": None,
        "providerErrorCode": None,
        "providerErrorMessage": None,
        "timeoutCategory": None,
    }


def fail(code, diagnostics):
    LAST_ASSISTANT_RESULT.set({"status": code, "diagnostics": diagnostics})
    raise AssistantProviderError(code, diagnostics)


def assistant_configuration(model=None) -> str:
    try:
        config = resolve(model=model)
        return "CONFIGURED" if config.api_key and config.model else "MISSING_CONFIGURATION"
    except ValueError:
        return "MISSING_CONFIGURATION"


def _resolve_json_ref(ref: str, defs: dict[str, Any]) -> Any:
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return {}
    parts = ref[2:].split("/")
    if len(parts) >= 2 and parts[0] in ("$defs", "definitions") and parts[1] in defs:
        return copy.deepcopy(defs[parts[1]])
    return {}


def clean_json_schema_for_gemini(schema: Any) -> Any:
    """Convert Pydantic/OpenAI JSON Schema (Draft 2020-12) into strict Gemini v1beta FunctionDeclaration Schema."""
    if not isinstance(schema, dict):
        return schema
    defs = {
        **(schema.get("$defs") if isinstance(schema.get("$defs"), dict) else {}),
        **(schema.get("definitions") if isinstance(schema.get("definitions"), dict) else {}),
    }

    def _walk(node: Any, depth: int = 0) -> Any:
        if depth > 24:
            return {"type": "object", "properties": {}}
        if isinstance(node, list):
            return [_walk(item, depth + 1) for item in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            resolved = _resolve_json_ref(node["$ref"], defs)
            merged = {**resolved, **{k: v for k, v in node.items() if k != "$ref"}}
            return _walk(merged, depth + 1)

        out: dict[str, Any] = {}
        prefix_items = node.get("prefixItems") if isinstance(node.get("prefixItems"), list) else None

        for key, value in node.items():
            if key in _UNSUPPORTED_SCHEMA_KEYS or key == "prefixItems":
                continue
            if key == "const":
                out["enum"] = [value]
                if "type" not in node:
                    if isinstance(value, bool):
                        out["type"] = "boolean"
                    elif isinstance(value, int):
                        out["type"] = "integer"
                    elif isinstance(value, float):
                        out["type"] = "number"
                    elif isinstance(value, str):
                        out["type"] = "string"
                continue
            if key == "allOf" and isinstance(value, list) and value:
                merged_props: dict[str, Any] = {}
                merged_req: list[str] = []
                first_branch: dict[str, Any] | None = None
                for sub in value:
                    walked_sub = _walk(sub, depth + 1)
                    if isinstance(walked_sub, dict):
                        if first_branch is None:
                            first_branch = walked_sub
                        if isinstance(walked_sub.get("properties"), dict):
                            merged_props.update(walked_sub["properties"])
                        if isinstance(walked_sub.get("required"), list):
                            for rk in walked_sub["required"]:
                                if rk not in merged_req:
                                    merged_req.append(rk)
                if merged_props:
                    out["type"] = "object"
                    out.setdefault("properties", {}).update(merged_props)
                    if merged_req:
                        out["required"] = merged_req
                elif first_branch:
                    out.update(first_branch)
                continue
            if key in ("anyOf", "oneOf") and isinstance(value, list):
                non_null = [v for v in value if not (isinstance(v, dict) and v.get("type") == "null")]
                has_null = len(non_null) < len(value)
                if non_null:
                    first = _walk(non_null[0], depth + 1)
                    if isinstance(first, dict):
                        out.update(first)
                        if has_null:
                            out["nullable"] = True
                elif has_null:
                    out["type"] = "string"
                    out["nullable"] = True
                continue
            if key == "properties" and isinstance(value, dict):
                out["properties"] = {
                    k: _walk(v, depth + 1)
                    for k, v in value.items()
                    if isinstance(v, dict)
                }
                continue
            if key == "items":
                if isinstance(value, list):
                    out["items"] = _walk(value[0], depth + 1) if value else {"type": "string"}
                elif isinstance(value, dict):
                    out["items"] = _walk(value, depth + 1)
                else:
                    out["items"] = {"type": "string"}
                continue
            if key == "required" and isinstance(value, list):
                out["required"] = [str(r) for r in value if isinstance(r, str)]
                continue
            if key == "type" and isinstance(value, list):
                non_null_types = [t for t in value if t != "null"]
                if non_null_types:
                    out["type"] = non_null_types[0]
                if "null" in value:
                    out["nullable"] = True
                continue
            if key in _GEMINI_ALLOWED_SCHEMA_KEYS:
                out[key] = _walk(value, depth + 1)

        # Convert Python tuple JSON Schema 2020-12 prefixItems -> OpenAPI 3.0 items
        if prefix_items is not None and "items" not in out:
            out.setdefault("type", "array")
            walked_first = _walk(prefix_items[0], depth + 1) if prefix_items else {"type": "string"}
            out["items"] = walked_first if isinstance(walked_first, dict) and walked_first else {"type": "string"}

        if "type" not in out:
            if "properties" in out:
                out["type"] = "object"
            elif "items" in out:
                out["type"] = "array"
            elif "enum" in out and isinstance(out["enum"], list) and out["enum"]:
                sample = out["enum"][0]
                out["type"] = (
                    "boolean" if isinstance(sample, bool)
                    else "integer" if isinstance(sample, int)
                    else "number" if isinstance(sample, float)
                    else "string"
                )

        if out.get("type") == "array":
            if not isinstance(out.get("items"), dict) or not out["items"]:
                out["items"] = {"type": "string"}
            elif "type" not in out["items"]:
                out["items"]["type"] = "string"

        if out.get("type") == "object":
            props = out.get("properties") if isinstance(out.get("properties"), dict) else {}
            out["properties"] = props
            if "required" in out:
                valid_req = [r for r in out["required"] if r in props]
                if valid_req:
                    out["required"] = valid_req
                else:
                    out.pop("required", None)
        elif "required" in out and "properties" not in out:
            out.pop("required", None)

        if "format" in out:
            allowed_fmts = _GEMINI_ALLOWED_FORMATS.get(str(out.get("type") or ""), frozenset())
            if str(out["format"]) not in allowed_fmts:
                out.pop("format", None)

        return {k: v for k, v in out.items() if k in _GEMINI_ALLOWED_SCHEMA_KEYS}

    cleaned = _walk(schema)
    if isinstance(cleaned, dict) and "type" not in cleaned:
        cleaned["type"] = "object"
        cleaned.setdefault("properties", {})
    return cleaned


def openai_tools_to_gemini(tools: list[dict] | None) -> list[dict] | None:
    if not tools:
        return None
    declarations: list[dict[str, Any]] = []
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        fn = tool.get("function") if tool.get("type") == "function" else tool
        if not isinstance(fn, dict) or not fn.get("name"):
            continue
        decl: dict[str, Any] = {
            "name": fn["name"],
            "description": fn.get("description") or "",
        }
        params = fn.get("parameters")
        if isinstance(params, dict):
            decl["parameters"] = clean_json_schema_for_gemini(params)
        declarations.append(decl)
    return [{"functionDeclarations": declarations}] if declarations else None


def _image_part_from_url(url: str) -> dict[str, Any]:
    if url.startswith("data:") and ";base64," in url:
        header, b64 = url.split(";base64,", 1)
        mime = header[5:] or "image/png"
        return {"inlineData": {"mimeType": mime, "data": b64}}
    return {"text": f"[image: {url}]"}


def openai_messages_to_gemini(messages: list[dict]) -> tuple[dict | None, list[dict]]:
    """Translate OpenAI-style chat/tool messages into Gemini (systemInstruction, contents)."""
    system_texts: list[str] = []
    contents: list[dict[str, Any]] = []
    call_id_to_name: dict[str, str] = {}

    def _append_turn(role: str, parts: list[dict[str, Any]]) -> None:
        if not parts:
            return
        if contents and contents[-1]["role"] == role:
            contents[-1]["parts"].extend(parts)
        else:
            contents.append({"role": role, "parts": parts})

    for msg in messages:
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        content = msg.get("content")
        if role == "system":
            if isinstance(content, str) and content.strip():
                system_texts.append(content)
            elif isinstance(content, list):
                for item in content:
                    if isinstance(item, dict) and item.get("text"):
                        system_texts.append(str(item["text"]))
            continue

        if role == "user":
            parts: list[dict[str, Any]] = []
            if isinstance(content, str):
                parts.append({"text": content})
            elif isinstance(content, list):
                for item in content:
                    if not isinstance(item, dict):
                        continue
                    if item.get("type") == "text":
                        parts.append({"text": str(item.get("text") or "")})
                    elif item.get("type") == "image_url" and isinstance(item.get("image_url"), dict):
                        parts.append(_image_part_from_url(str(item["image_url"].get("url") or "")))
            _append_turn("user", parts or [{"text": ""}])
            continue

        if role == "assistant":
            parts = []
            if isinstance(content, str) and content:
                parts.append({"text": content})
            for call in msg.get("tool_calls") or []:
                if not isinstance(call, dict):
                    continue
                fn = call.get("function") or {}
                fn_name = str(fn.get("name") or "")
                call_id = str(call.get("id") or "")
                if call_id and fn_name:
                    call_id_to_name[call_id] = fn_name
                raw_args = fn.get("arguments")
                parsed_args: dict[str, Any] = {}
                if isinstance(raw_args, dict):
                    parsed_args = raw_args
                elif isinstance(raw_args, str) and raw_args.strip():
                    try:
                        loaded = json.loads(raw_args)
                        parsed_args = loaded if isinstance(loaded, dict) else {"value": loaded}
                    except ValueError:
                        parsed_args = {}
                part_fc: dict[str, Any] = {"functionCall": {"name": fn_name, "args": parsed_args}}
                if isinstance(call.get("thoughtSignature"), str) and call["thoughtSignature"]:
                    part_fc["thoughtSignature"] = call["thoughtSignature"]
                parts.append(part_fc)
            _append_turn("model", parts or [{"text": ""}])
            continue

        if role == "tool":
            fn_name = str(msg.get("name") or call_id_to_name.get(str(msg.get("tool_call_id") or "")) or "tool")
            raw_content = msg.get("content")
            response_obj: Any
            if isinstance(raw_content, dict):
                response_obj = raw_content
            elif isinstance(raw_content, str):
                try:
                    loaded = json.loads(raw_content)
                    response_obj = loaded if isinstance(loaded, dict) else {"result": loaded}
                except ValueError:
                    response_obj = {"result": raw_content}
            else:
                response_obj = {"result": raw_content}
            _append_turn("user", [{"functionResponse": {"name": fn_name, "response": response_obj}}])

    system_instruction = {"parts": [{"text": "\n\n".join(system_texts)}]} if system_texts else None
    return system_instruction, contents


def extract_gemini_text_and_calls(body: dict) -> tuple[str, list[dict], str | None, dict]:
    """Extract normalized text, tool_calls, finish_reason, and usage from a Gemini generateContent response."""
    candidates = body.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return "", [], None, {}
    cand = candidates[0] if isinstance(candidates[0], dict) else {}
    finish_raw = cand.get("finishReason")
    finish_map = {"STOP": "stop", "MAX_TOKENS": "length", "SAFETY": "content_filter", "RECITATION": "content_filter"}
    finish_reason = finish_map.get(finish_raw, finish_raw.lower() if isinstance(finish_raw, str) else None)
    content_obj = cand.get("content") if isinstance(cand.get("content"), dict) else {}
    parts = content_obj.get("parts") if isinstance(content_obj.get("parts"), list) else []

    texts: list[str] = []
    tool_calls: list[dict] = []
    for idx, part in enumerate(parts):
        if not isinstance(part, dict):
            continue
        if isinstance(part.get("text"), str) and not part.get("thought"):
            texts.append(part["text"])
        if isinstance(part.get("functionCall"), dict):
            fc = part["functionCall"]
            call_entry: dict[str, Any] = {
                "id": f"call_{idx}",
                "type": "function",
                "function": {
                    "name": str(fc.get("name") or ""),
                    "arguments": json.dumps(fc.get("args") if isinstance(fc.get("args"), dict) else {}, ensure_ascii=False, separators=(",", ":")),
                },
            }
            if isinstance(part.get("thoughtSignature"), str) and part["thoughtSignature"]:
                call_entry["thoughtSignature"] = part["thoughtSignature"]
            tool_calls.append(call_entry)

    usage_meta = body.get("usageMetadata") if isinstance(body.get("usageMetadata"), dict) else {}
    usage: dict[str, Any] = {}
    prompt_tok = usage_meta.get("promptTokenCount")
    cand_tok = usage_meta.get("candidatesTokenCount")
    total_tok = usage_meta.get("totalTokenCount")
    thoughts_tok = usage_meta.get("thoughtsTokenCount")
    if isinstance(prompt_tok, int):
        usage["prompt_tokens"] = prompt_tok
    if isinstance(prompt_tok, int) and isinstance(total_tok, int) and isinstance(thoughts_tok, int) and thoughts_tok > 0:
        c_val = cand_tok if isinstance(cand_tok, int) else 0
        if total_tok == prompt_tok + c_val + thoughts_tok:
            usage["completion_tokens"] = c_val + thoughts_tok
        elif isinstance(cand_tok, int):
            usage["completion_tokens"] = cand_tok
    elif isinstance(cand_tok, int):
        usage["completion_tokens"] = cand_tok
    elif isinstance(thoughts_tok, int):
        usage["completion_tokens"] = thoughts_tok
    if isinstance(total_tok, int):
        usage["total_tokens"] = total_tok
    elif "prompt_tokens" in usage and "completion_tokens" in usage:
        usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
    if isinstance(thoughts_tok, int):
        usage["completion_tokens_details"] = {"reasoning_tokens": thoughts_tok}
    return "".join(texts), tool_calls, finish_reason, usage


async def _request(method, endpoint, *, model=None, timeout=None, payload=None, limit=100000):
    diagnostics = assistant_diagnostics(model)
    if method == "POST" and settings.GEMINI_ENFORCE_AGENT_BUDGET and not AGENT_BUDGET_RESERVED.get() and not settings.is_gemini_local_unlimited:
        fail("BUDGET_REQUIRED", diagnostics)
    try:
        config = resolve(model=model, timeout=timeout)
        if not config.api_key or (endpoint != "models" and not config.model):
            fail("MISSING_CONFIGURATION", diagnostics)
    except ValueError as exc:
        if isinstance(exc, AssistantProviderError):
            raise
        fail("MISSING_CONFIGURATION", diagnostics)
    is_models_get = method == "GET" and endpoint == "models"
    is_generate_post = method == "POST" and endpoint.startswith("models/") and endpoint.endswith(":generateContent")
    if not (is_models_get or is_generate_post):
        fail("INVALID_REQUEST", diagnostics)
    max_tokens_cap = 131072 if settings.is_gemini_local_unlimited else 32768
    if method == "POST":
        if not isinstance(payload, dict) or not isinstance(payload.get("contents"), list) or not payload["contents"]:
            fail("INVALID_REQUEST", diagnostics)
        gen_cfg = payload.get("generationConfig") or {}
        max_out = gen_cfg.get("maxOutputTokens")
        if max_out is not None and (type(max_out) is not int or not 0 < max_out <= max_tokens_cap):
            fail("INVALID_REQUEST", diagnostics)
    if method == "POST" and not AGENT_BUDGET_RESERVED.get() and not settings.is_gemini_local_unlimited:
        if config.base_url != DEFAULT_BASE_URL:
            fail("MISSING_CONFIGURATION", diagnostics)
        reserve_body = {
            "model": config.model,
            "messages": payload.get("contents", []),
            "max_tokens": (payload.get("generationConfig") or {}).get("maxOutputTokens") or 3500,
        }
        with reserve("gemini", reserve_body) as outcome:
            body = await _send(config, method, endpoint, payload, limit, diagnostics)
            returned_model = body.get("modelVersion")
            if isinstance(returned_model, str) and returned_model != config.model and not returned_model.startswith(config.model + "-"):
                fail("MODEL_MISMATCH", diagnostics)
            _, _, _, usage = extract_gemini_text_and_calls(body)
            outcome["usage"] = usage or None
            return body
    return await _send(config, method, endpoint, payload, limit, diagnostics)


async def _send(config, method, endpoint, payload, limit, diagnostics):
    try:
        async with httpx.AsyncClient(timeout=config.timeout, follow_redirects=False) as client:
            async with client.stream(
                method,
                config.url(endpoint),
                headers=config.headers(),
                **({"json": payload} if payload is not None else {}),
            ) as response:
                diagnostics["httpStatus"] = response.status_code
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > limit:
                        fail("INVALID_RESPONSE", diagnostics)
                if response.status_code >= 300:
                    try:
                        body = strict_json(data)
                        detail = body.get("error", body.get("detail", body))
                        if isinstance(detail, dict):
                            diagnostics["providerErrorCode"] = sanitized(detail.get("status") or detail.get("code") or detail.get("type"))
                            diagnostics["providerErrorMessage"] = sanitized(detail.get("message"))
                        elif isinstance(detail, str):
                            diagnostics["providerErrorMessage"] = sanitized(detail)
                    except (ValueError, TypeError, AttributeError):
                        pass
                    fail(
                        "RATE_LIMITED" if response.status_code == 429 else "UNAVAILABLE" if response.status_code >= 500 else "PROVIDER_ERROR",
                        diagnostics,
                    )
                body = strict_json(data)
                if not isinstance(body, dict):
                    fail("INVALID_RESPONSE", diagnostics)
                return body
    except httpx.TimeoutException as exc:
        diagnostics["timeoutCategory"] = type(exc).__name__
        fail("TIMEOUT", diagnostics)
    except httpx.RequestError:
        fail("UNAVAILABLE", diagnostics)
    except (ValueError, TypeError) as exc:
        if isinstance(exc, AssistantProviderError):
            raise
        fail("INVALID_RESPONSE", diagnostics)


async def generate_content(
    contents: list[dict],
    *,
    model: str | None = None,
    system_instruction: dict | None = None,
    generation_config: dict | None = None,
    tools: list[dict] | None = None,
    tool_config: dict | None = None,
    timeout: float | None = None,
    limit: int = 1_000_000,
) -> dict:
    config = resolve(model=model, timeout=timeout)
    payload: dict[str, Any] = {"contents": contents}
    if system_instruction:
        payload["systemInstruction"] = system_instruction
    if generation_config:
        payload["generationConfig"] = generation_config
    if tools:
        payload["tools"] = tools
    if tool_config:
        payload["toolConfig"] = tool_config
    return await _request("POST", f"models/{config.model}:generateContent", model=config.model, timeout=config.timeout, payload=payload, limit=limit)


async def _sse_lines(response):
    decoder = codecs.getincrementaldecoder("utf-8")()
    buffer = ""
    received = 0
    async for chunk in response.aiter_bytes():
        received += len(chunk)
        if received > 4_000_000:
            raise ValueError("Gemini response exceeds size limit")
        buffer += decoder.decode(chunk)
        while "\n" in buffer:
            line, buffer = buffer.split("\n", 1)
            if len(line) > 512_000:
                raise ValueError("Gemini SSE line exceeds size limit")
            yield line.rstrip("\r")
        if len(buffer) > 512_000:
            raise ValueError("Gemini SSE line exceeds size limit")
    buffer += decoder.decode(b"", final=True)
    if buffer:
        yield buffer.rstrip("\r")


async def stream_generate_content(
    contents: list[dict],
    *,
    model: str | None = None,
    system_instruction: dict | None = None,
    generation_config: dict | None = None,
    tools: list[dict] | None = None,
    tool_config: dict | None = None,
    timeout: float | None = None,
):
    config = resolve(model=model, timeout=timeout)
    if not config.api_key or not config.model:
        raise AssistantProviderError("MISSING_CONFIGURATION", assistant_diagnostics(model))
    payload: dict[str, Any] = {"contents": contents}
    if system_instruction:
        payload["systemInstruction"] = system_instruction
    if generation_config:
        payload["generationConfig"] = generation_config
    if tools:
        payload["tools"] = tools
    if tool_config:
        payload["toolConfig"] = tool_config

    text_acc = ""
    tool_calls: list[dict] = []
    usage: dict[str, Any] | None = None
    finish_reason: str | None = None
    returned_model: str | None = None
    thinking_sent = False

    async with httpx.AsyncClient(timeout=config.timeout, follow_redirects=False) as client:
        async with client.stream(
            "POST",
            config.url(f"models/{config.model}:streamGenerateContent?alt=sse"),
            headers={**config.headers(), "Content-Type": "application/json"},
            json=payload,
        ) as response:
            if response.status_code != 200:
                diagnostics = assistant_diagnostics(config.model)
                diagnostics["httpStatus"] = response.status_code
                fail(
                    "RATE_LIMITED" if response.status_code == 429 else "UNAVAILABLE" if response.status_code >= 500 else "PROVIDER_ERROR",
                    diagnostics,
                )
            async for line in _sse_lines(response):
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if not data or data == "[DONE]":
                    continue
                chunk = object_json(data)
                if isinstance(chunk.get("modelVersion"), str):
                    returned_model = chunk["modelVersion"]
                for cand in chunk.get("candidates") or []:
                    if not isinstance(cand, dict):
                        continue
                    parts = (cand.get("content") or {}).get("parts") or []
                    for part in parts:
                        if not isinstance(part, dict):
                            continue
                        if part.get("thought") and isinstance(part.get("text"), str):
                            if not thinking_sent:
                                thinking_sent = True
                                yield {"type": "progress", "text": "Reviewing the request…"}
                        elif isinstance(part.get("text"), str) and part["text"]:
                            text_acc += part["text"]
                            yield {"type": "delta", "text": part["text"]}
                        if isinstance(part.get("functionCall"), dict):
                            fc = part["functionCall"]
                            call_entry: dict[str, Any] = {
                                "id": f"call_{len(tool_calls)}",
                                "type": "function",
                                "function": {
                                    "name": str(fc.get("name") or ""),
                                    "arguments": json.dumps(fc.get("args") if isinstance(fc.get("args"), dict) else {}, ensure_ascii=False, separators=(",", ":")),
                                },
                            }
                            if isinstance(part.get("thoughtSignature"), str) and part["thoughtSignature"]:
                                call_entry["thoughtSignature"] = part["thoughtSignature"]
                            tool_calls.append(call_entry)
                    if cand.get("finishReason"):
                        finish_map = {"STOP": "stop", "MAX_TOKENS": "length", "SAFETY": "content_filter", "RECITATION": "content_filter"}
                        raw_fr = cand["finishReason"]
                        finish_reason = finish_map.get(raw_fr, raw_fr.lower() if isinstance(raw_fr, str) else None)
                if isinstance(chunk.get("usageMetadata"), dict):
                    _, _, _, parsed_usage = extract_gemini_text_and_calls(chunk)
                    if parsed_usage:
                        usage = parsed_usage
                        yield {"type": "usage", "usage": usage, "actual_charge": "UNKNOWN"}

    yield {
        "type": "completion",
        "message": {
            "role": "assistant",
            "content": text_acc or None,
            **({"tool_calls": tool_calls} if tool_calls else {}),
        },
        "usage": usage,
        "finish_reason": finish_reason,
        "returned_model": returned_model,
    }


async def completion(system: str, user: str, *, json_mode: bool = True) -> str:
    try:
        config = resolve(timeout=settings.GEMINI_PRIMARY_COMPLETION_TIMEOUT_SECONDS)
        if not config.api_key or not config.model:
            raise GeminiError("Configure GEMINI_API_KEY and GEMINI_CHAT_MODEL on the backend.")
        gen_cfg: dict[str, Any] = {
            "temperature": 0.2,
            "maxOutputTokens": 12000,
        }
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"
        body = await generate_content(
            [{"role": "user", "parts": [{"text": user}]}],
            model=config.model,
            system_instruction={"parts": [{"text": system}]} if system else None,
            generation_config=gen_cfg,
            timeout=config.timeout,
        )
        text, _, finish_reason, _ = extract_gemini_text_and_calls(body)
        if finish_reason in ("length", "max_tokens", "max_output_tokens"):
            raise GeminiError("The AI plan exceeded the response limit. Request a smaller building or fewer rooms.")
        if finish_reason not in (None, "stop"):
            raise GeminiError("Provider did not complete the plan.")
        if not isinstance(text, str) or not text.strip():
            raise GeminiError("Gemini returned an empty response. Please retry.")
        return text
    except AssistantProviderError as exc:
        if exc.code == "TIMEOUT":
            raise GeminiError("Gemini timed out. Your model is unchanged; please retry.") from exc
        raise GeminiError("Gemini request failed: " + exc.code + ". Check server configuration.") from exc
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        if isinstance(exc, GeminiError):
            raise
        raise GeminiError("Gemini returned invalid data or configuration. Please retry.") from exc


async def generate_json(system: str, user: str) -> dict:
    try:
        value = object_json(await completion(system, user, json_mode=True))
        if not isinstance(value, dict):
            raise GeminiError("Gemini returned invalid JSON. A building object is required.")
        return value
    except GeminiError:
        raise
    except (ValueError, TypeError) as exc:
        raise GeminiError("Gemini returned invalid JSON. Please revise the request and retry.") from exc


async def assistant_json(
    system: str,
    payload: dict,
    *,
    model=None,
    max_output_tokens: int = 3500,
    timeout=None,
    usage_sink=None,
    metadata_sink=None,
) -> dict:
    try:
        config = resolve(model=model, timeout=timeout) if assistant_configuration(model) == "CONFIGURED" else None
    except ValueError:
        fail("MISSING_CONFIGURATION", assistant_diagnostics(model))
    if config is None:
        fail("MISSING_CONFIGURATION", assistant_diagnostics(model))

    req_payload: dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": json.dumps(payload, separators=(",", ":"), default=str, allow_nan=False)}]}],
        "generationConfig": {
            "temperature": 0.1,
            "maxOutputTokens": max_output_tokens,
            "responseMimeType": "application/json",
        },
    }
    if system:
        req_payload["systemInstruction"] = {"parts": [{"text": system}]}

    body = await _request(
        "POST",
        f"models/{config.model}:generateContent",
        model=config.model,
        timeout=config.timeout,
        payload=req_payload,
    )
    diagnostics = assistant_diagnostics(model)
    diagnostics["httpStatus"] = 200
    from .response_metadata import response_metadata

    metadata = response_metadata(body, max_output_tokens)
    metadata["http_status"] = 200
    metadata["provider_status"] = "OK"
    if metadata_sink is not None:
        metadata_sink.append(metadata)
    diagnostics["responseMetadata"] = metadata
    try:
        text, _, _, usage = extract_gemini_text_and_calls(body)
        if usage_sink is not None:
            for key in ("prompt_tokens", "completion_tokens"):
                value = usage.get(key)
                usage_sink[key] = (
                    usage_sink.get(key, 0) + value
                    if type(value) is int and value >= 0 and usage_sink.get(key, 0) is not None
                    else None
                )
        if metadata["failure_class"]:
            fail("INVALID_RESPONSE", diagnostics)
        result = object_json(text)
        if not isinstance(result, dict):
            fail("INVALID_RESPONSE", diagnostics)
        LAST_ASSISTANT_RESULT.set({"status": "AVAILABLE", "diagnostics": diagnostics})
        return result
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
        if isinstance(exc, AssistantProviderError):
            raise
        fail("INVALID_RESPONSE", diagnostics)


def parse_model_catalogue(body) -> list[str]:
    if not isinstance(body, dict) or not isinstance(body.get("models"), list):
        raise AssistantProviderError("INVALID_MODEL_CATALOGUE")
    names: list[str] = []
    for item in body["models"]:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip():
            raise AssistantProviderError("INVALID_MODEL_CATALOGUE")
        raw_name = item["name"].strip()
        names.append(raw_name[len("models/"):] if raw_name.startswith("models/") else raw_name)
    return sorted(set(names))


async def list_models() -> list[str]:
    return parse_model_catalogue(await _request("GET", "models", limit=1_000_000))


_MODEL_CATALOGUE_CACHE: dict[tuple[str, str], tuple[float, list[str]]] = {}
_MODEL_CATALOGUE_TTL_SECONDS = 300.0


async def available_assistant_models() -> list[str]:
    try:
        cfg = resolve()
        key_fp = f"{len(cfg.api_key)}:{hash(cfg.api_key)}"
        cache_key = (cfg.base_url, key_fp)
    except ValueError:
        return await list_models()
    now = time.monotonic()
    cached = _MODEL_CATALOGUE_CACHE.get(cache_key)
    if cached is not None and (now - cached[0]) < _MODEL_CATALOGUE_TTL_SECONDS:
        return list(cached[1])
    models = await list_models()
    _MODEL_CATALOGUE_CACHE[cache_key] = (now, list(models))
    return models


async def health_check() -> dict:
    started = time.monotonic()
    diagnostics = assistant_diagnostics()
    if assistant_configuration() != "CONFIGURED":
        return {
            "status": "MISSING_CONFIGURATION",
            "configured": False,
            "baseHost": diagnostics["baseHost"],
            "basePath": diagnostics["basePath"],
            "modelCount": 0,
            "latencySeconds": round(time.monotonic() - started, 3),
            "diagnostics": diagnostics,
        }
    try:
        models = await list_models()
        diagnostics["httpStatus"] = 200
        return {
            "status": "AVAILABLE",
            "configured": True,
            "baseHost": diagnostics["baseHost"],
            "basePath": diagnostics["basePath"],
            "modelCount": len(models),
            "latencySeconds": round(time.monotonic() - started, 3),
            "diagnostics": diagnostics,
        }
    except AssistantProviderError as exc:
        return {
            "status": exc.code,
            "configured": True,
            "baseHost": exc.diagnostics.get("baseHost"),
            "basePath": exc.diagnostics.get("basePath"),
            "modelCount": 0,
            "latencySeconds": round(time.monotonic() - started, 3),
            "diagnostics": exc.diagnostics,
        }
