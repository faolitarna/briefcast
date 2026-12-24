"""The project config. Every environment variable is read here and nowhere else."""

from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from briefcast.errors import RequestRejected

# `uv sync` installs briefcast in editable mode, so this file stays inside the repository.
_REPO_ROOT = Path(__file__).resolve().parent.parent

# One fixed folder, so that a run from any folder finds the saved results and does not pay again.
RESULTS_DIR = _REPO_ROOT / "tmp"


class Settings(BaseSettings):
    """The settings, from the environment first and then from `.env`."""

    # An empty value counts as not set. Briefcast ignores other names in `.env`.
    model_config = SettingsConfigDict(env_file=_REPO_ROOT / ".env", env_ignore_empty=True, extra="ignore")

    # Optional here, so that briefcast can show its usage without a key.
    openrouter_api_key: SecretStr | None = None
    # OpenRouter model ID: https://openrouter.ai/anthropic/claude-sonnet-5.6
    llm_model: str = "anthropic/claude-sonnet-5.6"
    log_level: str = "INFO"


def require_api_key(settings: Settings) -> SecretStr:
    """Return the OpenRouter key.

    The key stays a `SecretStr`. Open it only in the call that builds the client, so that no log can show it.

    Raises:
        RequestRejected: The key is not set.
    """
    if settings.openrouter_api_key is None:
        raise RequestRejected("OPENROUTER_API_KEY is not set")
    return settings.openrouter_api_key
