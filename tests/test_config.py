"""Tests for briefcast/config.py. The `fixed_settings` fixture in conftest.py switches off the real `.env`."""

from pathlib import Path

import pytest

from briefcast.config import Settings, require_api_key
from briefcast.errors import RequestRejected


def test_api_key_is_never_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test-value")

    settings = Settings()

    assert "sk-test-value" not in f"{settings} {settings!r}"
    assert require_api_key(settings).get_secret_value() == "sk-test-value"


def test_empty_values_count_as_not_set(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("OPENROUTER_API_KEY", "LLM_MODEL", "LOG_LEVEL"):
        monkeypatch.setenv(name, "")

    settings = Settings()

    assert settings.llm_model == "anthropic/claude-sonnet-5.6"
    assert settings.log_level == "INFO"
    with pytest.raises(RequestRejected, match="OPENROUTER_API_KEY is not set"):
        require_api_key(settings)


def test_env_file_is_read_and_its_other_names_are_ignored(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("LOG_LEVEL", "ERROR")
    env_file = tmp_path / ".env"
    env_file.write_text('LLM_MODEL="test/model"\nLOG_LEVEL="DEBUG"\nOLD_SERVICE_KEY="unused"\n')

    settings = Settings(_env_file=env_file)

    assert settings.llm_model == "test/model"
    assert settings.log_level == "ERROR", "the environment has priority over .env"
