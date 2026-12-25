import json
import logging
from pathlib import Path

from briefcast.errors import LLMFailed, NoHighlightsFound
from briefcast.models import Chapter, ExtractionResult
from briefcast.prompts import load_prompt
from briefcast.retry import retry_call
from briefcast.tools.llm import call_llm

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_MAX_CHAPTERS = 5
_MAX_TOTAL_WORDS = 1500

# The reasons for the summary length are in docs/research/cheaper-summary-models.md.
_SUMMARY_SHARE = 0.10
_MAX_SUMMARY_MINUTES = 5
_SPOKEN_WORDS_PER_MINUTE = 150
# The overview has at most 40 words and the closing at most 25. Both limits are in the prompt.
_OVERVIEW_AND_CLOSING_WORDS = 65
# About 30 seconds. Without it, a podcast of less than about four minutes gets a negative number of words.
_MIN_SCRIPT_WORDS = 75
# The scripts may pass their target length by 10%.
_SCRIPT_WORDS_TOLERANCE = 1.1

_STRING = {"type": "string"}
# The shape that OpenRouter enforces: the same one as <output> in the prompt.
# The chapter and word limits are checked in code, because Anthropic does not enforce them in a schema.
_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "overview": _STRING,
        "closing": _STRING,
        "chapters": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "reasoning": _STRING,
                    "quotes": {"type": "array", "items": _STRING},
                    "title": _STRING,
                    "script": _STRING,
                },
                "required": ["reasoning", "quotes", "title", "script"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["overview", "closing", "chapters"],
    "additionalProperties": False,
}

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _target_script_words(duration_secs: float) -> int:
    """Return the target length of all chapter scripts together, for a podcast of this duration."""
    summary_minutes = min(duration_secs / 60 * _SUMMARY_SHARE, _MAX_SUMMARY_MINUTES)
    script_words = round(summary_minutes * _SPOKEN_WORDS_PER_MINUTE) - _OVERVIEW_AND_CLOSING_WORDS
    return max(script_words, _MIN_SCRIPT_WORDS)


def _build_prompt(transcript: str, duration_secs: float, output_language: str) -> str:
    script_words = _target_script_words(duration_secs)
    # str.replace avoids str.format() choking on {…} in the transcript, such as speaker labels.
    # The transcript goes in last, so that nothing in it is replaced.
    return (
        load_prompt("extract_highlights")
        .replace("{output_language}", output_language)
        .replace("{chapter_words}", str(round(script_words / _MAX_CHAPTERS / 10) * 10))
        .replace("{script_words}", str(script_words))
        .replace("{max_words}", str(round(script_words * _SCRIPT_WORDS_TOLERANCE)))
        .replace("{transcript}", transcript)
    )


def _parse_extraction_response(raw: str) -> ExtractionResult:
    """Parse and validate the LLM's JSON response into an ExtractionResult."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LLMFailed(f"Invalid JSON in LLM response: {exc}") from exc

    for key in ("overview", "closing", "chapters"):
        if key not in data:
            raise LLMFailed(f"Missing '{key}' key in LLM response")

    chapters_data = data["chapters"]

    if not chapters_data:
        raise NoHighlightsFound("The podcast has no clear main idea")

    if len(chapters_data) > _MAX_CHAPTERS:
        raise LLMFailed(f"LLM returned {len(chapters_data)} chapters, max is {_MAX_CHAPTERS}")

    try:
        chapters = [Chapter.from_dict(c) for c in chapters_data]
    except KeyError as exc:
        raise LLMFailed(f"Missing required field in LLM chapter: {exc}") from exc

    # Whitespace split is approximate but sufficient — exact count isn't critical,
    # just a safety net against the LLM generating walls of text.
    total_words = sum(len(c.script.split()) for c in chapters)
    if total_words > _MAX_TOTAL_WORDS:
        raise LLMFailed(f"Chapter scripts exceed {_MAX_TOTAL_WORDS} words: {total_words}")

    return ExtractionResult(overview=data["overview"], closing=data["closing"], chapters=chapters)


def _load_cache(path: Path) -> ExtractionResult:
    data = json.loads(path.read_text(encoding="utf-8"))
    result = ExtractionResult.from_dict(data)
    result.saved = True
    return result


def _write_cache(result: ExtractionResult, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(result.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def extract_highlights(
    transcript: str,
    cache_path: Path,
    duration_secs: float,
    output_language: str = "English",
) -> ExtractionResult:
    """Extract highlights from transcript text.

    cache_path: caller-supplied path for the JSON cache (e.g. work_dir / "chapters.json").
    duration_secs: length of the podcast, which sets the length of the summary.
    Results are written to cache_path after validation; re-run reads from cache.
    A failed call and an answer that fails the checks are both retried.
    """
    if cache_path.exists():
        return _load_cache(cache_path)

    prompt = _build_prompt(transcript, duration_secs, output_language)
    cost_of_all_attempts = 0.0

    def _attempt() -> ExtractionResult:
        nonlocal cost_of_all_attempts
        llm_result = call_llm(prompt, _RESPONSE_SCHEMA)
        cost_of_all_attempts += llm_result.cost
        return _parse_extraction_response(llm_result.content)

    result = retry_call(
        _attempt,
        (LLMFailed,),
        on_retry=lambda attempt, wait, exc: logger.warning("LLM retrying in %ds (attempt %d): %s", wait, attempt, exc),
    )
    result.llm_cost = cost_of_all_attempts
    _write_cache(result, cache_path)
    return result
