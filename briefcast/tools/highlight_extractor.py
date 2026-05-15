import json
import logging
from pathlib import Path

from briefcast.errors import LLMFailed, NoHighlightsFound
from briefcast.models import Chapter, ExtractionResult
from briefcast.prompts import load_prompt
from briefcast.tools.llm import call_llm

logger = logging.getLogger(__name__)


def extract(
    transcript: str,
    cache_path: Path,
    output_language: str = "English",
) -> ExtractionResult:
    """Extract highlights from transcript text.

    cache_path: caller-supplied path for the JSON cache (e.g. work_dir / "chapters.json").
    Results are written to cache_path after validation; re-run reads from cache.
    """
    if cache_path.exists():
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            # Old cache format — delete and re-extract with new prompt.
            logger.warning("Stale cache (old format) at %s — deleting, will re-extract.", cache_path.name)
            cache_path.unlink()
        else:
            return _load_cache(raw)

    # str.replace avoids str.format() choking on {…} in the prompt's JSON examples
    # or in speaker labels / timestamps in the transcript.
    prompt = (
        load_prompt("extract_highlights")
        .replace("{output_language}", output_language)
        .replace("{transcript}", transcript)
    )
    raw = call_llm([{"role": "user", "content": prompt}])

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LLMFailed(f"Invalid JSON in LLM response: {exc}") from exc

    for key in ("overview", "closing", "chapters"):
        if key not in data:
            raise LLMFailed(f"Missing '{key}' key in LLM response")

    overview: str = data["overview"]
    closing: str = data["closing"]
    chapters_data = data["chapters"]

    if not chapters_data:
        raise NoHighlightsFound("No actionable insights found")

    if len(chapters_data) > 5:
        raise LLMFailed(f"LLM returned {len(chapters_data)} chapters, max is 5")

    try:
        chapters = [Chapter.from_dict(c) for c in chapters_data]
    except KeyError as exc:
        raise LLMFailed(f"Missing required field in LLM chapter: {exc}") from exc

    # Whitespace split is approximate but sufficient — exact count isn't critical,
    # just a safety net against the LLM generating walls of text.
    total_words = sum(len(c.script.split()) for c in chapters)
    if total_words > 1500:
        raise LLMFailed(f"Chapter scripts exceed 1500 words: {total_words}")

    result = ExtractionResult(overview=overview, closing=closing, chapters=chapters)

    # Cache written only after all validation passes.
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(
            {
                "overview": result.overview,
                "closing": result.closing,
                "chapters": [
                    {
                        "title": c.title,
                        "script": c.script,
                        "quotes": c.quotes,
                        "reasoning": c.reasoning,
                    }
                    for c in result.chapters
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    return result


def _load_cache(data: dict) -> ExtractionResult:
    return ExtractionResult(
        overview=data["overview"],
        closing=data["closing"],
        chapters=[Chapter.from_dict(c) for c in data["chapters"]],
    )
