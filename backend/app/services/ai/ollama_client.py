"""Ollama local LLM client (httpx async, non-streaming)."""

from __future__ import annotations

from .strict_json import object_json
import logging
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class OllamaError(Exception):
    """Raised when Ollama is unreachable or returns an error."""


def ollama_base_url() -> str:
    return settings.OLLAMA_BASE_URL.rstrip("/")


async def check_ollama_available() -> dict[str, Any]:
    """Probe Ollama /api/tags. Returns availability + installed model names."""
    url = f"{ollama_base_url()}/api/tags"
    try:
        async with httpx.AsyncClient(timeout=5.0, trust_env=False) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = object_json(resp.content)
        models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
        configured = settings.OLLAMA_MODEL
        model_ready = any(
            m == configured or m.startswith(f"{configured}:")
            for m in models
        )
        return {
            "available": True,
            "models": models,
            "configured_model": configured,
            "configured_model_ready": model_ready,
        }
    except Exception as exc:
        logger.debug("Ollama unavailable (%s)", type(exc).__name__)
        return {
            "available": False,
            "models": [],
            "configured_model": settings.OLLAMA_MODEL,
            "configured_model_ready": False,
            "error": "OLLAMA_UNAVAILABLE",
        }


async def chat_completion(
    system: str,
    user: str,
    *,
    json_mode: bool = False,
) -> str:
    """Call Ollama /api/chat (stream=false). Returns assistant message content."""
    url = f"{ollama_base_url()}/api/chat"
    payload: dict[str, Any] = {
        "model": settings.OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "stream": False,
        "options": {"temperature": 0.2},
    }
    if json_mode:
        payload["format"] = "json"

    timeout = httpx.Timeout(settings.OLLAMA_TIMEOUT_SECONDS)
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            body = object_json(resp.content)
    except httpx.ConnectError as exc:
        raise OllamaError("Cannot connect to Ollama") from None
    except httpx.HTTPStatusError as exc:
        raise OllamaError(f"Ollama HTTP {exc.response.status_code}") from None
    except (ValueError, httpx.HTTPError):
        raise OllamaError("Ollama request failed") from None
    if body.get("done_reason") == "length" or not isinstance(body.get("message"), dict):
        raise OllamaError("Invalid Ollama completion")
    message = body.get("message") or {}
    content = message.get("content")
    if not content or not isinstance(content, str):
        raise OllamaError("Ollama returned empty assistant content")
    return content


def parse_json_from_text(text: str) -> dict:
    return object_json(text, fenced=True)
