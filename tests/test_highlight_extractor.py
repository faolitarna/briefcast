"""Tests for briefcast/tools/highlight_extractor.py — highlight extraction with caching.

No real API calls are made: tests mock call_llm, or run the SDK against a fake server.
"""

import json
from collections.abc import Generator
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from briefcast.errors import LLMFailed, NoHighlightsFound, RequestRejected
from briefcast.models import Chapter, ExtractionResult, LLMResult
from briefcast.tools.highlight_extractor import extract_highlights
from tests.fake_openrouter import FakeOpenRouter

_DURATION_SECS = 1800.0

_VALID_CHAPTER = {
    "title": "Use the 5-minute rule",
    "script": "Beat procrastination by committing to just five minutes of a task.",
    "quotes": ["just commit to five minutes"],
    "reasoning": "Concrete technique with a named method and clear action.",
}


@pytest.fixture(autouse=True)
def retry_sleep() -> Generator[MagicMock]:
    """No real waits between attempts."""
    mock_sleep = MagicMock()
    with patch("briefcast.retry.time.sleep", mock_sleep):
        yield mock_sleep


_VALID_LLM_RESULT = LLMResult(
    content=json.dumps(
        {
            "overview": "A discussion about productivity techniques.",
            "closing": "The conversation ends with a call to action.",
            "chapters": [_VALID_CHAPTER],
        }
    ),
    cost=0.01,
)


def _make_llm_result(chapters: list[dict[str, Any]]) -> LLMResult:
    return LLMResult(
        content=json.dumps(
            {
                "overview": "Overview text.",
                "closing": "Closing text.",
                "chapters": chapters,
            }
        ),
        cost=0.01,
    )


# ---------------------------------------------------------------------------
# Cache hit
# ---------------------------------------------------------------------------


def _make_cache(
    chapters: list[dict[str, Any]], overview: str = "Overview.", closing: str = "Closing."
) -> dict[str, Any]:
    return {"overview": overview, "closing": closing, "chapters": chapters}


def test_cache_hit_returns_chapters_without_llm_call(tmp_path: Path) -> None:
    """When cache_path already exists, return its contents without calling the LLM."""
    cache_path = tmp_path / "chapters.json"
    cache_path.write_text(json.dumps(_make_cache([_VALID_CHAPTER])), encoding="utf-8")

    with patch("briefcast.tools.highlight_extractor.call_llm") as mock_llm:
        result = extract_highlights("some transcript", cache_path, _DURATION_SECS)

    mock_llm.assert_not_called()
    assert len(result.chapters) == 1
    assert result.chapters[0].title == _VALID_CHAPTER["title"]


def test_cache_hit_preserves_all_fields(tmp_path: Path) -> None:
    """Cache load round-trips all Chapter and framing fields correctly."""
    cache_path = tmp_path / "chapters.json"
    cache_path.write_text(
        json.dumps(_make_cache([_VALID_CHAPTER], overview="My overview.", closing="My closing.")),
        encoding="utf-8",
    )

    result = extract_highlights("transcript", cache_path, _DURATION_SECS)

    ch = result.chapters[0]
    assert ch.title == _VALID_CHAPTER["title"]
    assert ch.script == _VALID_CHAPTER["script"]
    assert ch.quotes == _VALID_CHAPTER["quotes"]
    assert ch.reasoning == _VALID_CHAPTER["reasoning"]
    assert result.overview == "My overview."
    assert result.closing == "My closing."


# ---------------------------------------------------------------------------
# Cache miss — success path
# ---------------------------------------------------------------------------


def test_cache_miss_calls_llm_once(tmp_path: Path) -> None:
    """On a cache miss, call_llm is called exactly once."""
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESULT) as mock_llm:
        extract_highlights("transcript text", tmp_path / "chapters.json", _DURATION_SECS)

    mock_llm.assert_called_once()


def test_successful_extraction_returns_extraction_result(tmp_path: Path) -> None:
    """Successful extraction returns an ExtractionResult with chapters, overview, closing."""
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESULT):
        result = extract_highlights("transcript text", tmp_path / "chapters.json", _DURATION_SECS)

    assert isinstance(result, ExtractionResult)
    assert len(result.chapters) == 1
    assert isinstance(result.chapters[0], Chapter)
    assert isinstance(result.overview, str)
    assert isinstance(result.closing, str)


def test_successful_extraction_writes_cache(tmp_path: Path) -> None:
    """After extraction, cache_path is written with overview, closing, and chapters."""
    cache_path = tmp_path / "chapters.json"

    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESULT):
        extract_highlights("transcript text", cache_path, _DURATION_SECS)

    assert cache_path.exists()
    data = json.loads(cache_path.read_text())
    assert isinstance(data, dict)
    assert "overview" in data
    assert "closing" in data
    assert data["chapters"][0]["title"] == _VALID_CHAPTER["title"]


def test_cache_preserves_reasoning_and_quotes(tmp_path: Path) -> None:
    """Cache write includes reasoning and quotes (used for debugging, not audio)."""
    cache_path = tmp_path / "chapters.json"

    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESULT):
        extract_highlights("transcript text", cache_path, _DURATION_SECS)

    data = json.loads(cache_path.read_text())
    assert data["chapters"][0]["reasoning"] == _VALID_CHAPTER["reasoning"]
    assert data["chapters"][0]["quotes"] == _VALID_CHAPTER["quotes"]


# ---------------------------------------------------------------------------
# Failure: empty chapters
# ---------------------------------------------------------------------------


def test_empty_chapters_raises_no_highlights_found(tmp_path: Path) -> None:
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_result([])):
        with pytest.raises(NoHighlightsFound):
            extract_highlights("boring transcript", tmp_path / "chapters.json", _DURATION_SECS)


# ---------------------------------------------------------------------------
# Failure: too many chapters
# ---------------------------------------------------------------------------


def test_six_chapters_raises_llm_failed(tmp_path: Path) -> None:
    six_chapters = [_VALID_CHAPTER.copy() for _ in range(6)]
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_result(six_chapters)):
        with pytest.raises(LLMFailed, match="6 chapters"):
            extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)


def test_five_chapters_does_not_raise(tmp_path: Path) -> None:
    five_chapters = [_VALID_CHAPTER.copy() for _ in range(5)]
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_result(five_chapters)):
        result = extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)

    assert len(result.chapters) == 5


# ---------------------------------------------------------------------------
# Failure: word count exceeded
# ---------------------------------------------------------------------------


def test_word_count_over_1500_raises_llm_failed(tmp_path: Path) -> None:
    long_script = " ".join(["word"] * 1501)
    chapter = {**_VALID_CHAPTER, "script": long_script}
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_result([chapter])):
        with pytest.raises(LLMFailed, match="1500 words"):
            extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)


def test_word_count_exactly_1500_does_not_raise(tmp_path: Path) -> None:
    script_1500 = " ".join(["word"] * 1500)
    chapter = {**_VALID_CHAPTER, "script": script_1500}
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_result([chapter])):
        result = extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)

    assert len(result.chapters) == 1


def test_word_count_split_across_chapters(tmp_path: Path) -> None:
    script = " ".join(["word"] * 751)
    two_chapters = [{**_VALID_CHAPTER, "script": script} for _ in range(2)]
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_result(two_chapters)):
        with pytest.raises(LLMFailed, match="1500 words"):
            extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)


# ---------------------------------------------------------------------------
# Failure: JSON parse error
# ---------------------------------------------------------------------------


def test_invalid_json_raises_llm_failed(tmp_path: Path) -> None:
    bad_result = LLMResult(content="not valid json {{{{", cost=0.0)
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=bad_result):
        with pytest.raises(LLMFailed, match="Invalid JSON"):
            extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)


def test_missing_chapters_key_raises_llm_failed(tmp_path: Path) -> None:
    bad_result = LLMResult(content='{"overview": "x", "closing": "y"}', cost=0.0)
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=bad_result):
        with pytest.raises(LLMFailed, match="Missing 'chapters' key"):
            extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)


def test_missing_overview_key_raises_llm_failed(tmp_path: Path) -> None:
    bad = json.dumps({"closing": "y", "chapters": [_VALID_CHAPTER]})
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=LLMResult(content=bad, cost=0.0)):
        with pytest.raises(LLMFailed, match="Missing 'overview' key"):
            extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)


def test_missing_closing_key_raises_llm_failed(tmp_path: Path) -> None:
    bad = json.dumps({"overview": "x", "chapters": [_VALID_CHAPTER]})
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=LLMResult(content=bad, cost=0.0)):
        with pytest.raises(LLMFailed, match="Missing 'closing' key"):
            extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)


# ---------------------------------------------------------------------------
# LLMFailed from call_llm propagates
# ---------------------------------------------------------------------------


def test_llm_failed_from_call_llm_propagates(tmp_path: Path) -> None:
    from briefcast.errors import LLMFailed as LF

    with patch("briefcast.tools.highlight_extractor.call_llm", side_effect=LF("upstream error")):
        with pytest.raises(LLMFailed, match="upstream error"):
            extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)


# ---------------------------------------------------------------------------
# output_language
# ---------------------------------------------------------------------------


def test_default_output_language_is_english(tmp_path: Path) -> None:
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESULT) as mock_llm:
        extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)

    prompt_content = mock_llm.call_args[0][0]
    assert "Write everything in English:" in prompt_content


def test_non_default_output_language_forwarded_to_prompt(tmp_path: Path) -> None:
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESULT) as mock_llm:
        extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS, output_language="Polish")

    prompt_content = mock_llm.call_args[0][0]
    assert "Write everything in Polish:" in prompt_content


# ---------------------------------------------------------------------------
# Summary length — the word limits in the prompt that OpenRouter receives
# ---------------------------------------------------------------------------


def _requested_prompt(openrouter: FakeOpenRouter, cache_path: Path, duration_secs: float) -> str:
    openrouter.answer_chat(_VALID_LLM_RESULT.content)
    extract_highlights("transcript", cache_path, duration_secs)
    prompt = openrouter.requests[0]["messages"][0]["content"]
    assert isinstance(prompt, str)
    return prompt


def test_thirty_minutes_of_podcast_ask_for_a_three_minute_summary(openrouter: FakeOpenRouter, tmp_path: Path) -> None:
    prompt = _requested_prompt(openrouter, tmp_path / "chapters.json", duration_secs=30 * 60)

    assert "about 80 words, with the most important point first" in prompt
    assert "All scripts together have about 385 words, and never more than 424" in prompt
    assert "to stay under 424 words" in prompt


@pytest.mark.parametrize("minutes", [50, 51, 180])
def test_summary_never_gets_longer_than_five_minutes(openrouter: FakeOpenRouter, tmp_path: Path, minutes: int) -> None:
    prompt = _requested_prompt(openrouter, tmp_path / "chapters.json", duration_secs=minutes * 60)

    assert "All scripts together have about 685 words, and never more than 754" in prompt


@pytest.mark.parametrize("seconds", [20, 120, 5 * 60])
def test_short_podcast_still_gets_a_usable_length(openrouter: FakeOpenRouter, tmp_path: Path, seconds: int) -> None:
    """Without a minimum, a podcast of less than about four minutes would ask for a negative number of words."""
    prompt = _requested_prompt(openrouter, tmp_path / "chapters.json", duration_secs=seconds)

    assert "about 20 words, with the most important point first" in prompt
    assert "All scripts together have about 75 words, and never more than 82" in prompt


# ---------------------------------------------------------------------------
# Transcript brace collision
# ---------------------------------------------------------------------------


def test_transcript_with_braces_does_not_raise(tmp_path: Path) -> None:
    """Braces in transcript must pass through to the prompt without crashing."""
    brace_transcript = "Speaker {John}: I use the {pomodoro} technique every day."
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESULT) as mock_llm:
        extract_highlights(brace_transcript, tmp_path / "chapters.json", _DURATION_SECS)

    prompt_content = mock_llm.call_args[0][0]
    assert "{John}" in prompt_content
    assert "{pomodoro}" in prompt_content


# ---------------------------------------------------------------------------
# Retries — the real SDK against a fake OpenRouter server
# ---------------------------------------------------------------------------


def test_answer_that_fails_the_checks_is_retried(openrouter: FakeOpenRouter, tmp_path: Path) -> None:
    too_long = {**_VALID_CHAPTER, "script": " ".join(["word"] * 1501)}
    openrouter.answer_chat(_make_llm_result([too_long]).content, cost=0.002)
    openrouter.answer_chat(_VALID_LLM_RESULT.content, cost=0.003)

    result = extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)

    assert result.chapters[0].title == _VALID_CHAPTER["title"]
    assert len(openrouter.requests) == 2
    assert result.llm_cost == pytest.approx(0.005), "the failed attempt was paid for too"


def test_temporary_failure_is_retried(openrouter: FakeOpenRouter, tmp_path: Path) -> None:
    openrouter.answer_error(503, "overloaded")
    openrouter.answer_chat(_VALID_LLM_RESULT.content)

    result = extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)

    assert len(result.chapters) == 1


def test_stops_after_four_attempts(openrouter: FakeOpenRouter, retry_sleep: MagicMock, tmp_path: Path) -> None:
    openrouter.answer_chat("not json")
    cache_path = tmp_path / "chapters.json"

    with pytest.raises(LLMFailed, match="Invalid JSON"):
        extract_highlights("transcript", cache_path, _DURATION_SECS)

    assert len(openrouter.requests) == 4
    assert [wait.args[0] for wait in retry_sleep.call_args_list] == [5, 15, 30]
    assert not cache_path.exists()


@pytest.mark.parametrize("status", [401, 402])
def test_wrong_key_or_no_credits_is_not_retried(openrouter: FakeOpenRouter, tmp_path: Path, status: int) -> None:
    openrouter.answer_error(status, "refused")

    with pytest.raises(RequestRejected):
        extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)

    assert len(openrouter.requests) == 1


def test_no_highlights_is_not_retried(openrouter: FakeOpenRouter, tmp_path: Path) -> None:
    openrouter.answer_chat(_make_llm_result([]).content)

    with pytest.raises(NoHighlightsFound):
        extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)

    assert len(openrouter.requests) == 1


def test_requested_schema_names_every_field_the_checks_need(openrouter: FakeOpenRouter, tmp_path: Path) -> None:
    openrouter.answer_chat(_VALID_LLM_RESULT.content)

    extract_highlights("transcript", tmp_path / "chapters.json", _DURATION_SECS)

    schema = openrouter.requests[0]["response_format"]["json_schema"]["schema"]
    chapter_schema = schema["properties"]["chapters"]["items"]
    assert set(schema["required"]) == {"overview", "closing", "chapters"}
    assert set(chapter_schema["required"]) == {"title", "script", "quotes", "reasoning"}
