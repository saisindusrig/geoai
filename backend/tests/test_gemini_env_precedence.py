import json
from app.core.config import Settings, settings
from app.services.ai.gemini_config import safe_loading_diagnostics


def test_development_file_credential_overrides_parent(tmp_path, monkeypatch):
    path = tmp_path / "local.env"
    path.write_text("GEMINI_API_KEY=file-test-key\n", encoding="utf-8")
    monkeypatch.setenv("GEMINI_API_KEY", "parent-test-key")
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("GEMINI_PRIMARY_MODEL", "unchanged-primary")
    config = Settings(_env_file=path)
    assert config.GEMINI_API_KEY == "file-test-key"
    assert config.GEMINI_PRIMARY_MODEL == "unchanged-primary"


def test_google_ai_studio_alias_precedence(tmp_path, monkeypatch):
    path = tmp_path / "alias.env"
    path.write_text("GOOGLE_AI_STUDIO_API_KEY=alias-only-key\n", encoding="utf-8")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_AI_STUDIO_API_KEY", raising=False)
    monkeypatch.setenv("ENVIRONMENT", "development")
    config = Settings(_env_file=path)
    assert config.effective_gemini_api_key == "alias-only-key"

    both = tmp_path / "both.env"
    both.write_text("GEMINI_API_KEY=primary-key\nGOOGLE_AI_STUDIO_API_KEY=alias-key\n", encoding="utf-8")
    config_both = Settings(_env_file=both)
    assert config_both.effective_gemini_api_key == "primary-key"


def test_production_keeps_process_credential(tmp_path, monkeypatch):
    path = tmp_path / "local.env"
    path.write_text("GEMINI_API_KEY=file-test-key\n", encoding="utf-8")
    monkeypatch.setenv("GEMINI_API_KEY", "parent-test-key")
    monkeypatch.setenv("ENVIRONMENT", "production")
    assert Settings(_env_file=path, ENVIRONMENT="production").GEMINI_API_KEY == "parent-test-key"


def test_explicit_constructor_and_missing_file_fallback(tmp_path, monkeypatch):
    path = tmp_path / "local.env"
    path.write_text("GEMINI_API_KEY=file-test-key\n", encoding="utf-8")
    monkeypatch.setenv("GEMINI_API_KEY", "parent-test-key")
    assert Settings(_env_file=path, GEMINI_API_KEY="explicit-test-key").GEMINI_API_KEY == "explicit-test-key"
    assert Settings(_env_file=tmp_path / "missing.env").GEMINI_API_KEY == "parent-test-key"


def test_sanitized_source_diagnostics(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "private-fixture-key")
    text = json.dumps(safe_loading_diagnostics())
    assert "private-fixture-key" not in text
    assert "x-goog-api-key" not in text
    assert json.loads(text)["keyConfigured"] is True


def test_explicit_file_source_is_identified(tmp_path, monkeypatch):
    from app.services.ai import gemini_config
    monkeypatch.setattr(gemini_config, "_explicit_env_sources", {})
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "old-fixture")
    path = tmp_path / "diagnostic.env"
    path.write_text("GEMINI_API_KEY=explicit-private-fixture\n", encoding="utf-8")
    gemini_config.use_env_file(path)
    diagnostics = safe_loading_diagnostics()
    assert diagnostics["keySource"] == "explicit env file: " + str(path.resolve())
    assert "explicit-private-fixture" not in json.dumps(diagnostics)
