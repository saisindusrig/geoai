"""Tests for Ollama provider, copilot response shape, and AI_PROVIDER selection."""

import asyncio
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.core.config import settings
from app.services.ai import providers
from app.services.ai.ollama_client import OllamaError, chat_completion, check_ollama_available




def test_ollama_unavailable_handling():
    with patch("app.services.ai.ollama_client.httpx.AsyncClient") as mock_client:
        instance = mock_client.return_value.__aenter__.return_value
        instance.get = AsyncMock(side_effect=httpx.ConnectError("connection refused"))
        status = asyncio.run(check_ollama_available())
        assert status["available"] is False
        assert status["configured_model_ready"] is False


def test_ollama_chat_connect_error():
    with patch("app.services.ai.ollama_client.httpx.AsyncClient") as mock_client:
        instance = mock_client.return_value.__aenter__.return_value
        instance.post = AsyncMock(side_effect=httpx.ConnectError("refused"))
        with pytest.raises(OllamaError, match="Cannot connect"):
            asyncio.run(chat_completion("system", "user"))


@pytest.mark.parametrize("suffix", ["chat", "chat/stream"])
def test_retired_chat_never_calls_provider(client, suffix):
    project = client.post("/api/projects", json={"name":"Retired chat", "project_type":"flyover"})
    assert project.status_code == 201
    with patch("app.services.ai.nebius._request", new_callable=AsyncMock) as provider:
        result = client.post(f"/api/projects/{project.json()['id']}/ai/{suffix}", json={"message":"make 4 lanes"})
    assert result.status_code == 410
    assert "retired" in result.text
    provider.assert_not_awaited()


def test_retired_chat_still_checks_ownership(client):
    result = client.post("/api/projects/999999/ai/chat", json={"message":"hello"})
    assert result.status_code == 404


def test_system_status_includes_ollama(client):
    r = client.get("/api/system/status")
    assert r.status_code == 200
    body = r.json()
    assert "ollama" in body["ai"]
    ollama = body["ai"]["ollama"]
    assert "available" in ollama
    assert "model" in ollama
    assert "base_url" in ollama
    assert body["ai"]["active_provider"] in ("mock", "openai", "anthropic", "ollama", "nebius", "unavailable")


def test_ai_provider_chain_respects_mock():
    with patch.object(settings, "AI_PROVIDER", "mock"):
        with patch.object(settings, "OPENAI_API_KEY", "sk-test"):
            chain = providers._provider_chain()
            assert chain == []


def test_ai_provider_chain_ollama_primary():
    with patch.object(settings, "AI_PROVIDER", "ollama"):
        with patch.object(settings, "OPENAI_API_KEY", ""):
            chain = providers._provider_chain()
            assert chain[0] == "ollama"


def test_generate_design_json_falls_back_to_mock():
    async def _run():
        with patch.object(settings, "AI_PROVIDER", "ollama"):
            with patch(
                "app.services.ai.providers._ollama_generate_json",
                new=AsyncMock(side_effect=OllamaError("down")),
            ):
                with patch.object(settings, "OPENAI_API_KEY", ""):
                    with patch.object(settings, "ANTHROPIC_API_KEY", ""):
                        return await providers.generate_design_json(
                            "system", "user", "flyover", {"length_m": 400}
                        )

    design, name = asyncio.run(_run())
    assert name == "mock"
    assert design["project_type"] == "flyover"
