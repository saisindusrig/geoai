import asyncio
from contextvars import ContextVar
import json
import httpx
import pytest
from app.core.config import settings
from app.services.ai import gemini
from app.services.ai.gemini import assistant_json, AssistantProviderError, health_check


def transport(monkeypatch, handler):
    monkeypatch.setattr(gemini, "AGENT_BUDGET_RESERVED", ContextVar("mock_transport", default=True))
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AQ.SecretFixtureKey_1234567890abcdef")
    monkeypatch.setattr(settings, "GOOGLE_AI_STUDIO_API_KEY", "")
    monkeypatch.setattr(settings, "GEMINI_CHAT_MODEL", "gemini-2.5-flash")
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", "https://fixture.test/v1beta/")
    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))


@pytest.mark.parametrize("status,code", [(400, "PROVIDER_ERROR"), (401, "PROVIDER_ERROR"), (404, "PROVIDER_ERROR"), (429, "RATE_LIMITED"), (503, "UNAVAILABLE")])
def test_sanitized_http_diagnostics(monkeypatch, status, code):
    transport(monkeypatch, lambda req: httpx.Response(status, json={"error": {"status": "INVALID_ARGUMENT", "message": "AQ.SecretFixtureKey_1234567890abcdef AIzaFakeSecretToken1234567890123456 rejected"}}))
    with pytest.raises(AssistantProviderError) as error:
        asyncio.run(assistant_json("fixture", {}))
    assert error.value.code == code
    data = error.value.diagnostics
    assert data["httpStatus"] == status and data["configuredModel"] == "gemini-2.5-flash"
    assert data["baseHost"] == "fixture.test" and data["basePath"] == "/v1beta"
    assert data["providerErrorCode"] == "INVALID_ARGUMENT"
    assert "SecretFixtureKey" not in json.dumps(data) and "FakeSecretToken" not in json.dumps(data)


@pytest.mark.parametrize("exception,code,category", [(httpx.ConnectTimeout, "TIMEOUT", "ConnectTimeout"), (httpx.ReadTimeout, "TIMEOUT", "ReadTimeout"), (httpx.ConnectError, "UNAVAILABLE", None)])
def test_transport_failure_categories(monkeypatch, exception, code, category):
    def handler(req):
        raise exception("must not expose this", request=req)

    transport(monkeypatch, handler)
    with pytest.raises(AssistantProviderError) as error:
        asyncio.run(assistant_json("fixture", {}))
    assert error.value.code == code and error.value.diagnostics["timeoutCategory"] == category
    assert "must not expose" not in json.dumps(error.value.diagnostics)


def test_payload_endpoint_model_override_and_json(monkeypatch):
    def handler(req):
        assert str(req.url) == "https://fixture.test/v1beta/models/gemini-2.5-pro:generateContent"
        assert req.headers["x-goog-api-key"] == "AQ.SecretFixtureKey_1234567890abcdef"
        body = json.loads(req.content)
        assert body["systemInstruction"] == {"parts": [{"text": "fixture"}]}
        assert body["generationConfig"]["maxOutputTokens"] == 2000
        assert body["generationConfig"]["responseMimeType"] == "application/json"
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": '{"ok":true}'}]}, "finishReason": "STOP"}]})

    transport(monkeypatch, handler)
    assert asyncio.run(assistant_json("fixture", {}, model="gemini-2.5-pro", max_output_tokens=2000)) == {"ok": True}


def test_health_check_masks_credentials(monkeypatch):
    transport(monkeypatch, lambda req: httpx.Response(200, json={"models": [{"name": "models/gemini-2.5-flash"}]}))
    result = asyncio.run(health_check())
    assert result["status"] == "AVAILABLE"
    assert result["configured"] is True
    assert result["modelCount"] == 1
    assert "SecretFixtureKey" not in json.dumps(result)
