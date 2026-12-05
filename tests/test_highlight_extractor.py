"""Tests for briefcast/tools/highlight_extractor.py — highlight extraction with caching.

All tests mock call_llm; no real API calls are made.
"""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from briefcast.errors import LLMFailed, NoHighlightsFound
from briefcast.models import Chapter, ExtractionResult, LLMResult
from briefcast.tools.highlight_extractor import extract_highlights

_VALID_CHAPTER = {
    "title": "Use the 5-minute rule",
    "script": "Beat procrastination by committing to just five minutes of a task.",
    "quotes": ["just commit to five minutes"],
    "reasoning": "Concrete technique with a named method and clear action.",
}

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


def _make_llm_result(chapters: list[dict]) -> LLMResult:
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


def _make_cache(chapters: list[dict], overview: str = "Overview.", closing: str = "Closing.") -> dict:
    return {"overview": overview, "closing": closing, "chapters": chapters}


def test_cache_hit_returns_chapters_without_llm_call(tmp_path: Path) -> None:
    """When cache_path already exists, return its contents without calling the LLM."""
    cache_path = tmp_path / "chapters.json"
    cache_path.write_text(json.dumps(_make_cache([_VALID_CHAPTER])), encoding="utf-8")

    with patch("briefcast.tools.highlight_extractor.call_llm") as mock_llm:
        result = extract_highlights("some transcript", cache_path)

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

    result = extract_highlights("transcript", cache_path)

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
        extract_highlights("transcript text", tmp_path / "chapters.json")

    mock_llm.assert_called_once()


def test_successful_extraction_returns_extraction_result(tmp_path: Path) -> None:
    """Successful extraction returns an ExtractionResult with chapters, overview, closing."""
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESULT):
        result = extract_highlights("transcript text", tmp_path / "chapters.json")

    assert isinstance(result, ExtractionResult)
    assert len(result.chapters) == 1
    assert isinstance(result.chapters[0], Chapter)
    assert isinstance(result.overview, str)
    assert isinstance(result.closing, str)


def test_successful_extraction_writes_cache(tmp_path: Path) -> None:
    """After extraction, cache_path is written with overview, closing, and chapters."""
    cache_path = tmp_path / "chapters.json"

    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESULT):
        extract_highlights("transcript text", cache_path)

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
        extract_highlights("transcript text", cache_path)

    data = json.loads(cache_path.read_text())
    assert data["chapters"][0]["reasoning"] == _VALID_CHAPTER["reasoning"]
    assert data["chapters"][0]["quotes"] == _VALID_CHAPTER["quotes"]


# ---------------------------------------------------------------------------
# Failure: empty chapters
# ---------------------------------------------------------------------------


def test_empty_chapters_raises_no_highlights_found(tmp_path: Path) -> None:
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_result([])):
        with pytest.raises(NoHighlightsFound):
            extract_highlights("boring transcript", tmp_path / "chapters.json")


# ---------------------------------------------------------------------------
# Failure: too many chapters
# ---------------------------------------------------------------------------


def test_six_chapters_raises_llm_failed(tmp_path: Path) -> None:
    six_chapters = [_VALID_CHAPTER.copy() for _ in range(6)]
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_result(six_chapters)):
        with pytest.raises(LLMFailed, match="6 chapters"):
            extract_highlights("transcript", tmp_path / "chapters.json")


def test_five_chapters_does_not_raise(tmp_path: Path) -> None:
    five_chapters = [_VALID_CHAPTER.copy() for _ in range(5)]
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_result(five_chapters)):
        result = extract_highlights("transcript", tmp_path / "chapters.json")

    assert len(result.chapters) == 5


# ---------------------------------------------------------------------------
# Failure: word count exceeded
# ---------------------------------------------------------------------------


def test_word_count_over_1500_raises_llm_failed(tmp_path: Path) -> None:
    long_script = " ".join(["word"] * 1501)
    chapter = {**_VALID_CHAPTER, "script": long_script}
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_result([chapter])):
        with pytest.raises(LLMFailed, match="1500 words"):
            extract_highlights("transcript", tmp_path / "chapters.json")


def test_word_count_exactly_1500_does_not_raise(tmp_path: Path) -> None:
    script_1500 = " ".join(["word"] * 1500)
    chapter = {**_VALID_CHAPTER, "script": script_1500}
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_result([chapter])):
        result = extract_highlights("transcript", tmp_path / "chapters.json")

    assert len(result.chapters) == 1


def test_word_count_split_across_chapters(tmp_path: Path) -> None:
    script = " ".join(["word"] * 751)
    two_chapters = [{**_VALID_CHAPTER, "script": script} for _ in range(2)]
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_result(two_chapters)):
        with pytest.raises(LLMFailed, match="1500 words"):
            extract_highlights("transcript", tmp_path / "chapters.json")


# ---------------------------------------------------------------------------
# Failure: JSON parse error
# ---------------------------------------------------------------------------


def test_invalid_json_raises_llm_failed(tmp_path: Path) -> None:
    bad_result = LLMResult(content="not valid json {{{{", cost=0.0)
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=bad_result):
        with pytest.raises(LLMFailed, match="Invalid JSON"):
            extract_highlights("transcript", tmp_path / "chapters.json")


def test_missing_chapters_key_raises_llm_failed(tmp_path: Path) -> None:
    bad_result = LLMResult(content='{"overview": "x", "closing": "y"}', cost=0.0)
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=bad_result):
        with pytest.raises(LLMFailed, match="Missing 'chapters' key"):
            extract_highlights("transcript", tmp_path / "chapters.json")


def test_missing_overview_key_raises_llm_failed(tmp_path: Path) -> None:
    bad = json.dumps({"closing": "y", "chapters": [_VALID_CHAPTER]})
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=LLMResult(content=bad, cost=0.0)):
        with pytest.raises(LLMFailed, match="Missing 'overview' key"):
            extract_highlights("transcript", tmp_path / "chapters.json")


def test_missing_closing_key_raises_llm_failed(tmp_path: Path) -> None:
    bad = json.dumps({"overview": "x", "chapters": [_VALID_CHAPTER]})
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=LLMResult(content=bad, cost=0.0)):
        with pytest.raises(LLMFailed, match="Missing 'closing' key"):
            extract_highlights("transcript", tmp_path / "chapters.json")


# ---------------------------------------------------------------------------
# LLMFailed from call_llm propagates
# ---------------------------------------------------------------------------


def test_llm_failed_from_call_llm_propagates(tmp_path: Path) -> None:
    from briefcast.errors import LLMFailed as LF

    with patch("briefcast.tools.highlight_extractor.call_llm", side_effect=LF("upstream error")):
        with pytest.raises(LLMFailed, match="upstream error"):
            extract_highlights("transcript", tmp_path / "chapters.json")


# ---------------------------------------------------------------------------
# output_language
# ---------------------------------------------------------------------------


def test_default_output_language_is_english(tmp_path: Path) -> None:
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESULT) as mock_llm:
        extract_highlights("transcript", tmp_path / "chapters.json")

    prompt_content = mock_llm.call_args[0][0][0]["content"]
    assert "English" in prompt_content


def test_non_default_output_language_forwarded_to_prompt(tmp_path: Path) -> None:
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESULT) as mock_llm:
        extract_highlights("transcript", tmp_path / "chapters.json", output_language="Polish")

    prompt_content = mock_llm.call_args[0][0][0]["content"]
    assert prompt_content.count("Polish") >= 3


# ---------------------------------------------------------------------------
# Transcript brace collision
# ---------------------------------------------------------------------------


def test_transcript_with_braces_does_not_raise(tmp_path: Path) -> None:
    """Braces in transcript must pass through to the prompt without crashing."""
    brace_transcript = "Speaker {John}: I use the {pomodoro} technique every day."
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESULT) as mock_llm:
        extract_highlights(brace_transcript, tmp_path / "chapters.json")

    prompt_content = mock_llm.call_args[0][0][0]["content"]
    assert "{John}" in prompt_content
    assert "{pomodoro}" in prompt_content
