"""Tests for briefcast/tools/llm.py — LiteLLM wrapper with retry.

All tests mock litellm.completion; no real API calls are made.
"""

from unittest.mock import MagicMock, call, patch

import pytest

from briefcast.errors import LLMFailed
from briefcast.retry import _DEFAULT_WAITS as _RETRY_WAITS
from briefcast.tools.llm import _DEFAULT_MODEL, _REASONING_EFFORT, call_llm

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_response(content: str | None) -> MagicMock:
    """Build a minimal litellm response mock."""
    response = MagicMock()
    response.choices[0].message.content = content
    return response


# ---------------------------------------------------------------------------
# Success path
# ---------------------------------------------------------------------------


def test_call_llm_returns_content_on_first_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_MODEL", raising=False)
    messages = [{"role": "user", "content": "hello"}]
    with patch("briefcast.tools.llm.litellm.completion") as mock_completion:
        mock_completion.return_value = _make_response("world")
        result = call_llm(messages)

    assert result.content == "world"
    mock_completion.assert_called_once_with(model=_DEFAULT_MODEL, messages=messages, reasoning_effort=_REASONING_EFFORT)


def test_call_llm_returns_empty_string_as_is() -> None:
    """Empty content is returned without raising — caller validates."""
    messages = [{"role": "user", "content": "hello"}]
    with patch("briefcast.tools.llm.litellm.completion") as mock_completion:
        mock_completion.return_value = _make_response("")
        result = call_llm(messages)

    assert result.content == ""


def test_call_llm_returns_empty_string_when_content_is_none() -> None:
    """LiteLLM returns None content for tool calls / no-text responses — must be coerced to str."""
    messages = [{"role": "user", "content": "hello"}]
    with patch("briefcast.tools.llm.litellm.completion") as mock_completion:
        mock_completion.return_value = _make_response(None)
        result = call_llm(messages)

    assert result.content == ""
    assert isinstance(result.content, str)


# ---------------------------------------------------------------------------
# Model resolution: argument → env var → default
# ---------------------------------------------------------------------------


def test_call_llm_uses_explicit_model_argument(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_MODEL", raising=False)
    messages = [{"role": "user", "content": "hi"}]
    with patch("briefcast.tools.llm.litellm.completion") as mock_completion:
        mock_completion.return_value = _make_response("ok")
        call_llm(messages, model="anthropic/claude-3-haiku")

    mock_completion.assert_called_once_with(
        model="anthropic/claude-3-haiku", messages=messages, reasoning_effort=_REASONING_EFFORT
    )


def test_call_llm_uses_env_var_when_no_argument(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-4o-mini")
    messages = [{"role": "user", "content": "hi"}]
    with patch("briefcast.tools.llm.litellm.completion") as mock_completion:
        mock_completion.return_value = _make_response("ok")
        call_llm(messages)

    mock_completion.assert_called_once_with(
        model="openai/gpt-4o-mini", messages=messages, reasoning_effort=_REASONING_EFFORT
    )


def test_call_llm_falls_back_to_default_when_no_env_or_argument(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_MODEL", raising=False)
    messages = [{"role": "user", "content": "hi"}]
    with patch("briefcast.tools.llm.litellm.completion") as mock_completion:
        mock_completion.return_value = _make_response("ok")
        call_llm(messages)

    mock_completion.assert_called_once_with(model=_DEFAULT_MODEL, messages=messages, reasoning_effort=_REASONING_EFFORT)


def test_explicit_model_overrides_env_var(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-4o-mini")
    messages = [{"role": "user", "content": "hi"}]
    with patch("briefcast.tools.llm.litellm.completion") as mock_completion:
        mock_completion.return_value = _make_response("ok")
        call_llm(messages, model="anthropic/claude-3-haiku")

    mock_completion.assert_called_once_with(
        model="anthropic/claude-3-haiku", messages=messages, reasoning_effort=_REASONING_EFFORT
    )


# ---------------------------------------------------------------------------
# Retry behaviour
# ---------------------------------------------------------------------------


def test_call_llm_retries_on_failure_and_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fails twice, succeeds on third attempt — no LLMFailed raised."""
    monkeypatch.delenv("LLM_MODEL", raising=False)
    messages = [{"role": "user", "content": "hi"}]
    attempts = [RuntimeError("timeout"), RuntimeError("timeout"), _make_response("ok")]

    with (
        patch("briefcast.tools.llm.litellm.completion", side_effect=attempts),
        patch("briefcast.retry.time.sleep") as mock_sleep,
    ):
        result = call_llm(messages)

    assert result.content == "ok"
    # Slept before attempt 2 and 3 (_RETRY_WAITS[0] and [1])
    assert mock_sleep.call_args_list == [call(_RETRY_WAITS[0]), call(_RETRY_WAITS[1])]


def test_call_llm_raises_llm_failed_after_4_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    """All 4 attempts fail — must raise LLMFailed."""
    monkeypatch.delenv("LLM_MODEL", raising=False)
    messages = [{"role": "user", "content": "hi"}]

    with (
        patch(
            "briefcast.tools.llm.litellm.completion",
            side_effect=RuntimeError("api error"),
        ),
        patch("briefcast.retry.time.sleep"),
    ):
        with pytest.raises(LLMFailed):
            call_llm(messages)


def test_call_llm_makes_exactly_4_attempts_on_full_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_MODEL", raising=False)
    messages = [{"role": "user", "content": "hi"}]

    with (
        patch(
            "briefcast.tools.llm.litellm.completion",
            side_effect=RuntimeError("api error"),
        ) as mock_completion,
        patch("briefcast.retry.time.sleep"),
    ):
        with pytest.raises(LLMFailed):
            call_llm(messages)

    assert mock_completion.call_count == 4


def test_call_llm_sleep_waits_match_retry_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sleeps must be exactly _RETRY_WAITS values (no sleep on first attempt)."""
    monkeypatch.delenv("LLM_MODEL", raising=False)
    messages = [{"role": "user", "content": "hi"}]

    with (
        patch(
            "briefcast.tools.llm.litellm.completion",
            side_effect=RuntimeError("fail"),
        ),
        patch("briefcast.retry.time.sleep") as mock_sleep,
    ):
        with pytest.raises(LLMFailed):
            call_llm(messages)

    assert mock_sleep.call_count == len(_RETRY_WAITS)
    actual_waits = [c.args[0] for c in mock_sleep.call_args_list]
    assert actual_waits == list(_RETRY_WAITS)


def test_call_llm_no_sleep_on_first_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    """First attempt must not sleep."""
    monkeypatch.delenv("LLM_MODEL", raising=False)
    messages = [{"role": "user", "content": "hi"}]

    with (
        patch("briefcast.tools.llm.litellm.completion", return_value=_make_response("ok")),
        patch("briefcast.retry.time.sleep") as mock_sleep,
    ):
        call_llm(messages)

    mock_sleep.assert_not_called()


def test_call_llm_failed_message_includes_underlying_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """LLMFailed message must include the last error — primary debugging signal on exhaustion."""
    monkeypatch.delenv("LLM_MODEL", raising=False)
    messages = [{"role": "user", "content": "hi"}]

    with (
        patch(
            "briefcast.tools.llm.litellm.completion",
            side_effect=RuntimeError("upstream 503"),
        ),
        patch("briefcast.retry.time.sleep"),
    ):
        with pytest.raises(LLMFailed, match="upstream 503"):
            call_llm(messages)


def test_call_llm_passes_reasoning_effort(monkeypatch: pytest.MonkeyPatch) -> None:
    """reasoning_effort constant is forwarded to litellm.completion()."""
    monkeypatch.delenv("LLM_MODEL", raising=False)
    messages = [{"role": "user", "content": "hi"}]
    with patch("briefcast.tools.llm.litellm.completion") as mock_completion:
        mock_completion.return_value = _make_response("ok")
        call_llm(messages)
    assert mock_completion.call_args.kwargs["reasoning_effort"] == _REASONING_EFFORT
