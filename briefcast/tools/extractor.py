import json
from pathlib import Path

from briefcast.errors import LLMFailed, NoHighlightsFound
from briefcast.models import Chapter
from briefcast.prompts import load_prompt
from briefcast.tools.llm import call_llm


def extract(
    transcript: str,
    cache_path: Path,
    output_language: str = "English",
) -> list[Chapter]:
    """Extract actionable highlights from transcript text.

    cache_path: caller-supplied path for the JSON cache (e.g. work_dir / "chapters.json").
    Results are written to cache_path after validation; re-run reads from cache.
    """
    if cache_path.exists():
        return _load_cache(cache_path)

    # Escape braces in transcript so str.format() doesn't choke on speaker labels,
    # timestamps, or JSON snippets that happen to contain {…} tokens.
    safe_transcript = transcript.replace("{", "{{").replace("}", "}}")
    prompt = load_prompt("extract_highlights").format(
        transcript=safe_transcript,
        output_language=output_language,
    )
    raw = call_llm([{"role": "user", "content": prompt}])

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LLMFailed(f"Invalid JSON in LLM response: {exc}") from exc

    if "chapters" not in data:
        raise LLMFailed("Missing 'chapters' key in LLM response")

    chapters_data = data["chapters"]

    if not chapters_data:
        raise NoHighlightsFound("No actionable insights found")

    if len(chapters_data) > 5:
        raise LLMFailed(f"LLM returned {len(chapters_data)} chapters, max is 5")

    chapters = [
        Chapter(
            title=c["title"],
            script=c["script"],
            quotes=c["quotes"],
            reasoning=c["reasoning"],
        )
        for c in chapters_data
    ]

    total_words = sum(len(c.script.split()) for c in chapters)
    if total_words > 1500:
        raise LLMFailed(f"Chapter scripts exceed 1500 words: {total_words}")

    # Cache written only after all validation passes.
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(
            [
                {
                    "title": c.title,
                    "script": c.script,
                    "quotes": c.quotes,
                    "reasoning": c.reasoning,
                }
                for c in chapters
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    return chapters


def _load_cache(path: Path) -> list[Chapter]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        Chapter(
            title=c["title"],
            script=c["script"],
            quotes=c["quotes"],
            reasoning=c["reasoning"],
        )
        for c in data
    ]
