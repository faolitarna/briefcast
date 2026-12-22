"""Tests for briefcast/tools/llm.py — one LLM call through the OpenRouter SDK.

The real SDK runs against a fake server (see `openrouter` in conftest.py); no real API calls are made.
"""

import logging

import httpx
import pytest

from briefcast.errors import LLMFailed, RequestRejected
from briefcast.tools.llm import call_llm
from tests.fake_openrouter import FakeOpenRouter

_PROMPT = "hello"
_SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}}}


# ---------------------------------------------------------------------------
# Success path
# ---------------------------------------------------------------------------


def test_returns_content_and_the_cost_openrouter_reports(openrouter: FakeOpenRouter) -> None:
    openrouter.answer_chat("world", cost=0.0031)

    result = call_llm(_PROMPT, _SCHEMA)

    assert result.content == "world"
    assert result.cost == 0.0031


def test_asks_for_enforced_json_only_from_providers_that_support_it(openrouter: FakeOpenRouter) -> None:
    openrouter.answer_chat("{}")

    call_llm(_PROMPT, _SCHEMA)

    request = openrouter.requests[0]
    assert request["messages"] == [{"role": "user", "content": "hello"}]
    assert request["reasoning"] == {"effort": "medium"}
    assert request["provider"] == {"require_parameters": True}
    assert request["response_format"]["type"] == "json_schema"
    assert request["response_format"]["json_schema"]["strict"] is True
    assert request["response_format"]["json_schema"]["schema"] == _SCHEMA


def test_missing_content_becomes_an_empty_string(openrouter: FakeOpenRouter) -> None:
    openrouter.answer_chat(None)

    assert call_llm(_PROMPT, _SCHEMA).content == ""


def test_missing_cost_is_logged_and_counted_as_zero(
    openrouter: FakeOpenRouter, caplog: pytest.LogCaptureFixture
) -> None:
    openrouter.answer_chat("ok", cost=None)

    with caplog.at_level(logging.WARNING, logger="briefcast"):
        result = call_llm(_PROMPT, _SCHEMA)

    assert result.cost == 0.0
    assert "no cost" in caplog.text


# ---------------------------------------------------------------------------
# Model: env var → default
# ---------------------------------------------------------------------------


def test_default_model_is_sonnet(openrouter: FakeOpenRouter) -> None:
    openrouter.answer_chat("ok")

    call_llm(_PROMPT, _SCHEMA)

    assert openrouter.requests[0]["model"] == "anthropic/claude-sonnet-5.6"


def test_llm_model_overrides_the_default(openrouter: FakeOpenRouter, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-5.4")
    openrouter.answer_chat("ok")

    call_llm(_PROMPT, _SCHEMA)

    assert openrouter.requests[0]["model"] == "openai/gpt-5.4"


# ---------------------------------------------------------------------------
# Failures: which error the caller sees
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("status", [408, 429, 500, 503, 529])
def test_temporary_failure_is_retryable_and_sent_once(openrouter: FakeOpenRouter, status: int) -> None:
    openrouter.answer_error(status, "try later")

    with pytest.raises(LLMFailed, match=f"{status}: try later"):
        call_llm(_PROMPT, _SCHEMA)

    assert len(openrouter.requests) == 1, "the SDK must not retry on its own"


@pytest.mark.parametrize("status", [400, 401, 402, 403, 404])
def test_refused_request_is_not_retryable(openrouter: FakeOpenRouter, status: int) -> None:
    openrouter.answer_error(status, "refused")

    with pytest.raises(RequestRejected, match=f"{status}: refused"):
        call_llm(_PROMPT, _SCHEMA)


@pytest.mark.parametrize(
    "failure", [httpx.ReadTimeout("slow"), httpx.ConnectError("down"), httpx.DecodingError("bad gzip")]
)
def test_no_answer_is_retryable(openrouter: FakeOpenRouter, failure: Exception) -> None:
    openrouter.answers.append(failure)

    with pytest.raises(LLMFailed):
        call_llm(_PROMPT, _SCHEMA)


def test_answer_in_an_unknown_shape_is_retryable(openrouter: FakeOpenRouter) -> None:
    openrouter.answers.append((200, {"error": {"code": 502, "message": "provider failed"}}))

    with pytest.raises(LLMFailed):
        call_llm(_PROMPT, _SCHEMA)


def test_missing_key_stops_before_any_request(openrouter: FakeOpenRouter, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY")

    with pytest.raises(RequestRejected, match="OPENROUTER_API_KEY"):
        call_llm(_PROMPT, _SCHEMA)

    assert openrouter.requests == []
