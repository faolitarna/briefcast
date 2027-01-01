"""Shared test fixtures for the Briefcast test suite.

Fixtures defined here are automatically available in every test file —
pytest discovers this file by convention (no imports needed).
"""

from collections.abc import Callable
from unittest.mock import MagicMock

import httpx
import pytest
from hypothesis import settings
from pydantic_settings import SettingsConfigDict

from briefcast.config import Settings
from tests.fake_openrouter import FakeOpenRouter

# Property tests run the same 20 examples each time. For an important algorithm or a numerical calculation,
# add @settings(max_examples=100) to the test.
settings.register_profile("checks", max_examples=20, derandomize=True, database=None)
settings.load_profile("checks")


def pytest_sessionfinish(session: pytest.Session) -> None:
    """Fail a run that skipped tests, because pytest reports it as a success."""
    reporter = session.config.pluginmanager.get_plugin("terminalreporter")
    if reporter and reporter.stats.get("skipped") and session.exitstatus == pytest.ExitCode.OK:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


@pytest.fixture(autouse=True)
def fixed_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give each test the same settings, so that the owner's real key and settings never enter a test."""
    without_env_file = SettingsConfigDict(**{**Settings.model_config, "env_file": None})
    monkeypatch.setattr(Settings, "model_config", without_env_file)
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("LLM_MODEL", raising=False)


@pytest.fixture
def openrouter(monkeypatch: pytest.MonkeyPatch) -> FakeOpenRouter:
    fake = FakeOpenRouter()
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", lambda _transport, request: fake.handle(request))
    return fake


@pytest.fixture
def make_ydl_context() -> Callable[..., MagicMock]:
    """Factory fixture that builds a fake yt_dlp.YoutubeDL context manager.

    Why a factory instead of a plain fixture?
    Each test may need different titles or filenames, so the fixture
    returns a callable rather than a pre-built object.  This keeps
    tests readable — you see exactly what data a test depends on.

    Usage inside a test:
        def test_something(make_ydl_context):
            ctx = make_ydl_context(title="My Podcast", filename="tmp/My Podcast.webm")

    How the mock works:
        yt_dlp.YoutubeDL is used as a context manager:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.extract_info(...)

        MagicMock automatically supports __enter__ / __exit__, so we only
        need to wire __enter__ to return the mock itself (the "ydl" variable
        inside the with-block).
    """

    def _factory(title: str = "My Video", filename: str = "tmp/My Video.webm") -> MagicMock:
        ctx = MagicMock()
        # Make the context manager return itself as the bound variable.
        ctx.__enter__.return_value = ctx
        # __exit__ returning False means "don't suppress exceptions" — correct default.
        ctx.__exit__.return_value = False
        ctx.extract_info.return_value = {"title": title}
        ctx.prepare_filename.return_value = filename
        return ctx

    return _factory
