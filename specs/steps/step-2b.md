# Step: 2b — Highlight Extractor

## Status
draft

## Goal
`extract(transcript, url_hash)` returns `list[Chapter]` via a single LLM call with reasoning, producing evidence-grounded chapters with validation and `./tmp/` caching.

## Decisions
- Single LLM call with `reasoning_effort="high"` — model identifies quotes and synthesises chapters in one pass
- Output type: `list[Chapter]` dataclass (`title`, `script`, `quotes`, `reasoning`)
- LLM output includes per-chapter `reasoning` (why this insight is actionable) and `quotes` (supporting evidence from transcript) — both kept in cache for debugging
- Zero insights: raise `NoHighlightsFound(reason)` — not empty list
- Word count breach (>1500): raise `LLMFailed(reason)` — treat as bad LLM response, allow retry
- Too many chapters (>5): raise `LLMFailed(reason)`
- Cache path: `./tmp/{url_hash}_chapters.json`; check before LLM call, write after success
- Prompt instructs LLM to return JSON only; parse failures raise `LLMFailed`
- Prompt lives as `.txt` file in `briefcast/prompts/` — loaded at runtime via `pathlib`, no Jinja
- Prompt file: `extract_highlights.txt` (single prompt)
- Transcript injected via Python `str.format()` after loading the template

## Open questions
- Prompt text for `extract_highlights.txt` — user will provide

## Inputs
- `transcript: str` — full transcript text (from `transcribe()["text"]`)
- `url_hash: str` — 16-char hex SHA-256 prefix of URL; used as cache key

## Outputs
- `list[Chapter]` — validated, 1–5 chapters, ≤1500 words total across all `script` fields

## Files
- `briefcast/models.py`: create — `Chapter` dataclass
- `briefcast/tools/extractor.py`: create — single-call extraction, validation, cache
- `briefcast/prompts/__init__.py`: create — `load_prompt(name)` helper
- `briefcast/prompts/extract_highlights.txt`: create — extraction prompt (user-provided)

## Data contracts

**`Chapter` dataclass (`briefcast/models.py`):**
- `title: str` — short chapter title
- `script: str` — spoken content for TTS (≤2500 chars per chapter enforced in Phase 3)
- `quotes: list[str]` — most important verbatim transcript excerpts this chapter is grounded in
- `reasoning: str` — model's rationale for why this chapter is actionable (kept for debugging, not used in audio)

**`extract(transcript: str, url_hash: str) -> list[Chapter]`**
- Raises `NoHighlightsFound(reason)` when LLM returns empty chapters array or signals no actionable content
- Raises `LLMFailed(reason)` on JSON parse failure, >5 chapters, or >1500 total words

**Cache JSON schema** (`./tmp/{url_hash}_chapters.json`):
```
[{"title": str, "script": str, "quotes": [str, ...], "reasoning": str}, ...]
```

**LLM output schema** (instructed in prompt):
```json
{
  "chapters": [
    {
      "reasoning": "Why this insight is actionable and worth highlighting",
      "quotes": ["Verbatim quote from transcript", ...],
      "title": "Short chapter title",
      "script": "Spoken content for the audio chapter"
    }
  ]
}
```
- `reasoning` comes first in the schema to encourage the model to think before writing the script
- Empty `"chapters": []` signals no actionable content found

**Prompt contract:**
- Input: full transcript text (injected via `{transcript}` placeholder)
- Instruction: identify actionable insights grounded in transcript evidence; produce titled chapters with supporting quotes and reasoning
- Output: JSON object with `chapters` array; each chapter has `reasoning`, `quotes`, `title`, `script`
- Constraints communicated in prompt: max 5 chapters, combined script ≤1500 words, no fabrication

## Workflow
1. Check `./tmp/{url_hash}_chapters.json`; if exists, deserialise and return
2. Load prompt from `briefcast/prompts/extract_highlights.txt`
3. Inject transcript into prompt via `str.format()`
4. Call `call_llm` with assembled messages
5. Parse response as JSON; on failure raise `LLMFailed("Invalid JSON in LLM response")`
6. If `chapters` is `[]`: raise `NoHighlightsFound("No actionable insights found")`
7. Validate: `len(chapters) > 5` → raise `LLMFailed`
8. Validate: total word count > 1500 → raise `LLMFailed`
9. Write chapters to `./tmp/{url_hash}_chapters.json`
10. Return `list[Chapter]`

## Tier split
- Tier 0: `Chapter` dataclass, JSON parsing, word count / chapter count validation, cache read/write
- Tier 1: `call_llm()` invocation (external I/O)
- Tier 2: prompt content and LLM reasoning (extraction quality)

## Failure modes
- JSON parse fails: `LLMFailed("Invalid JSON in LLM response")`
- `chapters` key missing: `LLMFailed("Missing 'chapters' key in LLM response")`
- `chapters` is `[]`: `NoHighlightsFound("No actionable insights found")`
- `len(chapters) > 5`: `LLMFailed(f"LLM returned {n} chapters, max is 5")`
- Total words > 1500: `LLMFailed(f"Chapter scripts exceed 1500 words: {n}")`
- `call_llm` raises `LLMFailed`: propagate as-is

## Acceptance criteria
- [ ] `Chapter` dataclass in `briefcast/models.py` with `title`, `script`, `quotes`, `reasoning`
- [ ] Cache hit: if `./tmp/{url_hash}_chapters.json` exists, return without LLM call
- [ ] Cache miss: single `call_llm` invocation
- [ ] Empty `chapters` array → raises `NoHighlightsFound`
- [ ] >5 chapters → raises `LLMFailed`
- [ ] >1500 total words → raises `LLMFailed`
- [ ] JSON parse failure → raises `LLMFailed`
- [ ] Successful extraction writes JSON to `./tmp/{url_hash}_chapters.json`
- [ ] `reasoning` and `quotes` fields preserved in cache
- [ ] No external API calls in tests (`call_llm` mocked)

## Out of scope
- Per-chapter character count validation (Phase 3 / TTS step)
- Translation (Phase 4)
- Prompt tuning and quality iteration (manual, outside spec process)
