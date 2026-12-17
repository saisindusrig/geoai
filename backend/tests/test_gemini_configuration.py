import asyncio
import json
from contextvars import ContextVar

import httpx
import pytest

from app.core.config import settings
from app.services.ai import gemini
from app.services.ai.gemini_config import normalize_base, normalize_key, resolve, use_env_file
from app.services.ai.provider import AssistantProviderError
from evals.connectivity import check, match_candidates
from evals.run_geoai import load, parser, run


@pytest.mark.parametrize("value", ["https://fixture.test", "https://fixture.test/", "https://fixture.test/v1beta", " https://fixture.test/v1beta/ "])
def test_base_normalized_once(value):
    assert normalize_base(value) == "https://fixture.test/v1beta"


@pytest.mark.parametrize("value", ["http://fixture.test/v1beta", "https://fixture.test/v1beta/v1beta", "https://fixture.test/v1beta/models", "https://user:secret@fixture.test/v1beta", "https://fixture.test/v1beta?key=secret"])
def test_invalid_base(value):
    with pytest.raises(ValueError):
        normalize_base(value)


@pytest.mark.parametrize("value", [" key-value \n", '"key-value"', "'key-value'", "Bearer key-value"])
def test_key_normalization(value):
    assert normalize_key(value) == "key-value"


@pytest.mark.parametrize("synthetic_key", [
    "AQ.FixtureSyntheticKey_1234567890abcdef",
    "AIzaFixtureSyntheticKey_1234567890abcdef",
])
def test_accepts_aq_and_aiza_key_formats(monkeypatch, synthetic_key):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", synthetic_key)
    monkeypatch.setattr(settings, "GOOGLE_AI_STUDIO_API_KEY", "")
    monkeypatch.setattr(settings, "GEMINI_CHAT_MODEL", "gemini-2.5-flash")
    config = resolve()
    assert config.api_key == synthetic_key
    assert config.headers() == {"x-goog-api-key": synthetic_key}
    assert synthetic_key not in repr(config)


def test_internal_key_whitespace_rejected():
    with pytest.raises(ValueError):
        normalize_key("key\nvalue")


def test_authoritative_resolution_precedence_and_header(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(settings, "GOOGLE_AI_STUDIO_API_KEY", " alias-fixture-secret ")
    monkeypatch.setattr(settings, "GEMINI_CHAT_MODEL", " models/gemini-2.5-flash ")
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", " https://override.fixture/v1beta/ ")
    config = resolve()
    assert config.model == "gemini-2.5-flash" and config.api_key == "alias-fixture-secret"
    assert "alias-fixture-secret" not in repr(config)
    assert config.headers() == {"x-goog-api-key": "alias-fixture-secret"}
    assert config.url("models") == "https://override.fixture/v1beta/models"
    assert config.url("models/gemini-2.5-flash:generateContent") == "https://override.fixture/v1beta/models/gemini-2.5-flash:generateContent"
    assert config.url("models/gemini-2.5-flash:streamGenerateContent?alt=sse") == "https://override.fixture/v1beta/models/gemini-2.5-flash:streamGenerateContent?alt=sse"
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "primary-fixture-secret")
    assert resolve().api_key == "primary-fixture-secret"
    assert resolve(model="gemini-2.5-pro").model == "gemini-2.5-pro"


def test_explicit_env_file_overrides_stale_process(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "stale-fixture")
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", "https://default.fixture/v1beta")
    monkeypatch.setattr(settings, "GEMINI_CHAT_MODEL", "gemini-2.5-flash")
    monkeypatch.setattr(settings, "GEMINI_TIMEOUT_SECONDS", 60)
    path = tmp_path / "local.env"
    path.write_text("GEMINI_API_KEY=fresh-fixture\nGEMINI_BASE_URL=https://new.fixture/v1beta\nGEMINI_TIMEOUT_SECONDS=20\n", encoding="utf-8")
    use_env_file(path)
    assert resolve().api_key == "fresh-fixture" and resolve().timeout == 20
    assert resolve().base_url == "https://new.fixture/v1beta"


def mock_transport(monkeypatch, handler):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "fixture-secret")
    monkeypatch.setattr(settings, "GEMINI_CHAT_MODEL", "gemini-2.5-flash")
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", "https://fixture.test/v1beta")
    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))


def test_401_sanitized_and_no_chat_retry(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(401, json={"error": {"status": "UNAUTHENTICATED", "message": "fixture-secret AQ.FakeSecretToken1234567890123456 unauthorized"}})

    mock_transport(monkeypatch, handler)
    result = asyncio.run(check())
    assert len(calls) == 1 and calls[0].method == "GET"
    assert calls[0].headers["x-goog-api-key"] == "fixture-secret"
    assert result["completion_requests"] == 0
    assert result["model_list"]["diagnostics"]["httpStatus"] == 401
    text = json.dumps(result)
    assert "fixture-secret" not in text and "FakeSecretToken" not in text


@pytest.mark.parametrize("value", [{}, {"models": {}}, {"models": [{}]}, {"models": [{"name": None}]}, {"models": [{"name": " "}]}])
def test_malformed_catalogue(value):
    with pytest.raises(AssistantProviderError):
        gemini.parse_model_catalogue(value)


def test_catalogue_parser_deduplicates():
    assert gemini.parse_model_catalogue({"models": [{"name": "models/gemini-2.5-pro"}, {"name": "models/gemini-2.5-flash"}, {"name": "gemini-2.5-flash"}]}) == [
        "gemini-2.5-flash",
        "gemini-2.5-pro",
    ]


def test_missing_candidate_not_substituted():
    config, _ = load()
    result = match_candidates(config, ["gemini-2.5-pro", "gemini-1.5-flash"])
    assert result.candidates[0].verified
    flash = next(c for c in result.candidates if c.key == "flash")
    assert flash.availability == "UNAVAILABLE" and flash.model_id is None and not flash.verified


def test_exact_candidate_matching():
    config, _ = load()
    result = match_candidates(config, ["gemini-2.5-pro", "gemini-2.5-flash"])
    assert next(c for c in result.candidates if c.key == "pro").model_id == "gemini-2.5-pro"
    assert next(c for c in result.candidates if c.key == "flash").model_id == "gemini-2.5-flash"


def test_pilot_selection_and_budget():
    args = parser().parse_args(["--models", "pro,flash", "--pilot", "--dry-run"])
    result = asyncio.run(run(args))
    assert result["cases"] == 5 and len(result["categories"]) == 5 and result["paid_requests"] == 0
    assert result["request_upper_bound"] == 60
    args = parser().parse_args(["--all", "--pilot", "--dry-run"])
    assert asyncio.run(run(args))["request_upper_bound"] == 90


def test_pilot_selector_conflict():
    args = parser().parse_args(["--all", "--pilot", "--case", "multi_asset_001", "--dry-run"])
    with pytest.raises(ValueError):
        asyncio.run(run(args))


def test_transport_shared_by_completion_and_assistant(monkeypatch):
    monkeypatch.setattr(gemini, "AGENT_BUDGET_RESERVED", ContextVar("mock_transport", default=True))
    calls = []

    def handler(request):
        calls.append(str(request.url))
        assert request.headers["x-goog-api-key"] == "fixture-secret"
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": '{"status":"ok"}'}]}, "finishReason": "STOP"}]})

    mock_transport(monkeypatch, handler)
    assert asyncio.run(gemini.completion("system", "test")) == '{"status":"ok"}'
    assert asyncio.run(gemini.assistant_json("system", {})) == {"status": "ok"}
    assert calls == ["https://fixture.test/v1beta/models/gemini-2.5-flash:generateContent"] * 2


def test_openai_to_gemini_tool_and_history_adapters():
    tools = [
        {
            "type": "function",
            "function": {
                "name": "inspect_model",
                "description": "Inspect saved model.",
                "parameters": {
                    "$schema": "https://json-schema.org/draft/2020-12/schema",
                    "type": "object",
                    "additionalProperties": False,
                    "$defs": {"Item": {"type": "object", "additionalProperties": False, "properties": {"id": {"type": "string"}}}},
                    "properties": {
                        "item": {"$ref": "#/$defs/Item"},
                        "limit": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
                    },
                    "required": ["item"],
                },
            },
        }
    ]
    converted_tools = gemini.openai_tools_to_gemini(tools)
    decl = converted_tools[0]["functionDeclarations"][0]
    assert decl["name"] == "inspect_model"
    assert "$schema" not in decl["parameters"]
    assert "additionalProperties" not in decl["parameters"]
    assert "$defs" not in decl["parameters"]
    assert decl["parameters"]["properties"]["item"]["type"] == "object"
    assert decl["parameters"]["properties"]["limit"] == {"type": "integer", "nullable": True}

    sys_inst, contents = gemini.openai_messages_to_gemini([
        {"role": "system", "content": "Be concise."},
        {"role": "user", "content": "Check beam"},
        {"role": "assistant", "content": "Checking.", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "inspect_model", "arguments": '{"id":"b1"}'}}]},
        {"role": "tool", "tool_call_id": "c1", "content": '{"ok":true}'},
    ])
    assert sys_inst == {"parts": [{"text": "Be concise."}]}
    assert contents[0] == {"role": "user", "parts": [{"text": "Check beam"}]}
    assert contents[1]["role"] == "model"
    assert contents[1]["parts"][1] == {"functionCall": {"name": "inspect_model", "args": {"id": "b1"}}}
    assert contents[2] == {"role": "user", "parts": [{"functionResponse": {"name": "inspect_model", "response": {"ok": True}}}]}


def test_stream_generate_content_parses_sse_events(monkeypatch):
    chunks = [
        {"modelVersion": "gemini-2.5-flash", "candidates": [{"content": {"parts": [{"thought": True, "text": "Thinking..."}]}}]},
        {"candidates": [{"content": {"parts": [{"text": "Hello "}, {"functionCall": {"name": "read_context", "args": {"scope": "all"}}}]}}]},
        {"candidates": [{"content": {"parts": [{"text": "world"}]}, "finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "totalTokenCount": 15}},
    ]
    sse_body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks)
    mock_transport(monkeypatch, lambda _req: httpx.Response(200, text=sse_body))

    async def run_stream():
        return [ev async for ev in gemini.stream_generate_content([{"role": "user", "content": "hi"}])]

    events = asyncio.run(run_stream())
    assert any(ev["type"] == "progress" for ev in events)
    assert [ev["text"] for ev in events if ev["type"] == "delta"] == ["Hello ", "world"]
    comp = events[-1]
    assert comp["type"] == "completion"
    assert comp["message"]["content"] == "Hello world"
    assert comp["message"]["tool_calls"][0]["function"] == {"name": "read_context", "arguments": '{"scope":"all"}'}
    assert comp["usage"]["prompt_tokens"] == 10 and comp["usage"]["completion_tokens"] == 5


def test_gemini3_thought_signature_and_thoughts_token_accounting(monkeypatch):
    from app.services.assistant import accounting, site_provider

    sig = "Eo4DCosDAVjVB3vcSignature"
    body = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"functionCall": {"name": "read_context", "args": {"project_id": 58}}, "thoughtSignature": sig}
                    ]
                },
                "finishReason": "STOP",
            }
        ],
        "usageMetadata": {
            "promptTokenCount": 48,
            "candidatesTokenCount": 1,
            "thoughtsTokenCount": 59,
            "totalTokenCount": 108,
        },
    }
    _text, calls, finish_reason, usage = gemini.extract_gemini_text_and_calls(body)
    assert finish_reason == "stop"
    assert calls[0]["thoughtSignature"] == sig
    assert usage == {
        "prompt_tokens": 48,
        "completion_tokens": 60,
        "total_tokens": 108,
        "completion_tokens_details": {"reasoning_tokens": 59},
    }
    quote = accounting.reported_accounting(
        {"model": "gemini-3.5-flash-lite", "input_token_bound": 500, "output_token_cap": 1000},
        usage,
    )
    assert quote is not None and quote["tokens"] == 108 and quote["within_bound"] is True

    _, contents = gemini.openai_messages_to_gemini([
        {"role": "user", "content": "Check project 58"},
        {"role": "assistant", "content": None, "tool_calls": calls},
        {"role": "tool", "tool_call_id": calls[0]["id"], "name": "read_context", "content": '{"ok":true}'},
    ])
    assert contents[1]["parts"][0]["thoughtSignature"] == sig

    sse_chunk = json.dumps({
        "modelVersion": "gemini-3.5-flash-lite",
        "candidates": [{"index": 0, "content": {"parts": [{"functionCall": {"name": "read_context", "args": {}}, "thoughtSignature": sig}]}, "finishReason": "STOP"}],
        "usageMetadata": body["usageMetadata"],
    })
    responses = [
        httpx.Response(200, text=f"data: {sse_chunk}\n\ndata: [DONE]\n\n"),
        httpx.Response(404, json={"error": {"message": "models/gemini-2.5-flash is no longer available"}}),
    ]
    mock_transport(monkeypatch, lambda _req: responses.pop(0))
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", site_provider.DEFAULT_BASE_URL)

    async def collect():
        return [ev async for ev in site_provider.stream([{"role": "user", "content": "hi"}], "gemini-3.5-flash-lite", [])]

    events = asyncio.run(collect())
    assert events[-1]["message"]["tool_calls"][0]["thoughtSignature"] == sig

    with pytest.raises(site_provider.ProviderFailure, match="Selected Gemini model"):
        asyncio.run(collect())
