"""Tests for briefcast/tools/highlight_extractor.py — highlight extraction with caching.

All tests mock call_llm; no real API calls are made.
"""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from briefcast.errors import LLMFailed, NoHighlightsFound
from briefcast.models import Chapter
from briefcast.tools.highlight_extractor import extract

_VALID_CHAPTER = {
    "title": "Use the 5-minute rule",
    "script": "Beat procrastination by committing to just five minutes of a task.",
    "quotes": ["just commit to five minutes"],
    "reasoning": "Concrete technique with a named method and clear action.",
}

_VALID_LLM_RESPONSE = json.dumps({"chapters": [_VALID_CHAPTER]})


def _make_llm_response(chapters: list[dict]) -> str:
    return json.dumps({"chapters": chapters})


# ---------------------------------------------------------------------------
# Cache hit
# ---------------------------------------------------------------------------


def test_cache_hit_returns_chapters_without_llm_call(tmp_path):
    """When cache_path already exists, return its contents without calling the LLM."""
    cache_path = tmp_path / "chapters.json"
    cache_path.write_text(json.dumps([_VALID_CHAPTER]), encoding="utf-8")

    with patch("briefcast.tools.highlight_extractor.call_llm") as mock_llm:
        chapters = extract("some transcript", cache_path)

    mock_llm.assert_not_called()
    assert len(chapters) == 1
    assert chapters[0].title == _VALID_CHAPTER["title"]


def test_cache_hit_preserves_all_fields(tmp_path):
    """Cache load round-trips all Chapter fields correctly."""
    cache_path = tmp_path / "chapters.json"
    cache_path.write_text(json.dumps([_VALID_CHAPTER]), encoding="utf-8")

    chapters = extract("transcript", cache_path)

    ch = chapters[0]
    assert ch.title == _VALID_CHAPTER["title"]
    assert ch.script == _VALID_CHAPTER["script"]
    assert ch.quotes == _VALID_CHAPTER["quotes"]
    assert ch.reasoning == _VALID_CHAPTER["reasoning"]


# ---------------------------------------------------------------------------
# Cache miss — success path
# ---------------------------------------------------------------------------


def test_cache_miss_calls_llm_once(tmp_path):
    """On a cache miss, call_llm is called exactly once."""
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESPONSE) as mock_llm:
        extract("transcript text", tmp_path / "chapters.json")

    mock_llm.assert_called_once()


def test_successful_extraction_returns_chapters(tmp_path):
    """Successful extraction returns a list of Chapter instances."""
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESPONSE):
        chapters = extract("transcript text", tmp_path / "chapters.json")

    assert isinstance(chapters, list)
    assert len(chapters) == 1
    assert isinstance(chapters[0], Chapter)


def test_successful_extraction_writes_cache(tmp_path):
    """After extraction, cache_path is written with valid JSON chapter data."""
    cache_path = tmp_path / "chapters.json"

    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESPONSE):
        extract("transcript text", cache_path)

    assert cache_path.exists()
    data = json.loads(cache_path.read_text())
    assert isinstance(data, list)
    assert data[0]["title"] == _VALID_CHAPTER["title"]


def test_cache_preserves_reasoning_and_quotes(tmp_path):
    """Cache write includes reasoning and quotes (used for debugging, not audio)."""
    cache_path = tmp_path / "chapters.json"

    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESPONSE):
        extract("transcript text", cache_path)

    data = json.loads(cache_path.read_text())
    assert data[0]["reasoning"] == _VALID_CHAPTER["reasoning"]
    assert data[0]["quotes"] == _VALID_CHAPTER["quotes"]


# ---------------------------------------------------------------------------
# Failure: empty chapters
# ---------------------------------------------------------------------------


def test_empty_chapters_raises_no_highlights_found(tmp_path):
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_response([])):
        with pytest.raises(NoHighlightsFound):
            extract("boring transcript", tmp_path / "chapters.json")


# ---------------------------------------------------------------------------
# Failure: too many chapters
# ---------------------------------------------------------------------------


def test_six_chapters_raises_llm_failed(tmp_path):
    six_chapters = [_VALID_CHAPTER.copy() for _ in range(6)]
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_response(six_chapters)):
        with pytest.raises(LLMFailed, match="6 chapters"):
            extract("transcript", tmp_path / "chapters.json")


def test_five_chapters_does_not_raise(tmp_path):
    five_chapters = [_VALID_CHAPTER.copy() for _ in range(5)]
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_response(five_chapters)):
        chapters = extract("transcript", tmp_path / "chapters.json")

    assert len(chapters) == 5


# ---------------------------------------------------------------------------
# Failure: word count exceeded
# ---------------------------------------------------------------------------


def test_word_count_over_1500_raises_llm_failed(tmp_path):
    long_script = " ".join(["word"] * 1501)
    chapter = {**_VALID_CHAPTER, "script": long_script}
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_response([chapter])):
        with pytest.raises(LLMFailed, match="1500 words"):
            extract("transcript", tmp_path / "chapters.json")


def test_word_count_exactly_1500_does_not_raise(tmp_path):
    script_1500 = " ".join(["word"] * 1500)
    chapter = {**_VALID_CHAPTER, "script": script_1500}
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_response([chapter])):
        chapters = extract("transcript", tmp_path / "chapters.json")

    assert len(chapters) == 1


def test_word_count_split_across_chapters(tmp_path):
    script = " ".join(["word"] * 751)
    two_chapters = [{**_VALID_CHAPTER, "script": script} for _ in range(2)]
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_make_llm_response(two_chapters)):
        with pytest.raises(LLMFailed, match="1500 words"):
            extract("transcript", tmp_path / "chapters.json")


# ---------------------------------------------------------------------------
# Failure: JSON parse error
# ---------------------------------------------------------------------------


def test_invalid_json_raises_llm_failed(tmp_path):
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value="not valid json {{{{"):
        with pytest.raises(LLMFailed, match="Invalid JSON"):
            extract("transcript", tmp_path / "chapters.json")


def test_missing_chapters_key_raises_llm_failed(tmp_path):
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value='{"result": []}'):
        with pytest.raises(LLMFailed, match="Missing 'chapters' key"):
            extract("transcript", tmp_path / "chapters.json")


# ---------------------------------------------------------------------------
# LLMFailed from call_llm propagates
# ---------------------------------------------------------------------------


def test_llm_failed_from_call_llm_propagates(tmp_path):
    from briefcast.errors import LLMFailed as LF

    with patch("briefcast.tools.highlight_extractor.call_llm", side_effect=LF("upstream error")):
        with pytest.raises(LLMFailed, match="upstream error"):
            extract("transcript", tmp_path / "chapters.json")


# ---------------------------------------------------------------------------
# output_language
# ---------------------------------------------------------------------------


def test_default_output_language_is_english(tmp_path):
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESPONSE) as mock_llm:
        extract("transcript", tmp_path / "chapters.json")

    prompt_content = mock_llm.call_args[0][0][0]["content"]
    assert "English" in prompt_content


def test_non_default_output_language_forwarded_to_prompt(tmp_path):
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESPONSE) as mock_llm:
        extract("transcript", tmp_path / "chapters.json", output_language="Polish")

    prompt_content = mock_llm.call_args[0][0][0]["content"]
    assert prompt_content.count("Polish") >= 3


# ---------------------------------------------------------------------------
# Transcript brace collision
# ---------------------------------------------------------------------------


def test_transcript_with_braces_does_not_raise(tmp_path):
    """Braces in transcript must not crash str.format() in the prompt builder."""
    brace_transcript = "Speaker {John}: I use the {pomodoro} technique every day."
    with patch("briefcast.tools.highlight_extractor.call_llm", return_value=_VALID_LLM_RESPONSE) as mock_llm:
        extract(brace_transcript, tmp_path / "chapters.json")

    prompt_content = mock_llm.call_args[0][0][0]["content"]
    assert "{John}" in prompt_content
    assert "{pomodoro}" in prompt_content
