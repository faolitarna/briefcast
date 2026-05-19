import json
import logging
from pathlib import Path

from briefcast.errors import LLMFailed, NoHighlightsFound
from briefcast.models import Chapter, ExtractionResult
from briefcast.prompts import load_prompt
from briefcast.tools.llm import call_llm

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_MAX_CHAPTERS = 5
_MAX_TOTAL_WORDS = 1500

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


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
        raise NoHighlightsFound("No actionable insights found")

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
    return ExtractionResult.from_dict(data)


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
    output_language: str = "English",
) -> ExtractionResult:
    """Extract highlights from transcript text.

    cache_path: caller-supplied path for the JSON cache (e.g. work_dir / "chapters.json").
    Results are written to cache_path after validation; re-run reads from cache.
    """
    if cache_path.exists():
        return _load_cache(cache_path)

    # str.replace avoids str.format() choking on {…} in the prompt's JSON examples
    # or in speaker labels / timestamps in the transcript.
    prompt = (
        load_prompt("extract_highlights")
        .replace("{output_language}", output_language)
        .replace("{transcript}", transcript)
    )
    llm_result = call_llm([{"role": "user", "content": prompt}])

    result = _parse_extraction_response(llm_result.content)
    result.llm_cost = llm_result.cost
    _write_cache(result, cache_path)
    return result
