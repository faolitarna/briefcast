# Step: 2b — Highlight Extractor

## Status
ready

## Goal
`extract(transcript, url_hash)` returns `list[Chapter]` via two-call evidence-first LLM extraction with validation and `./tmp/` caching.

## Decisions
- Two LLM calls: Call 1 extracts quotes, Call 2 synthesises chapters from those quotes only
- Output type: `list[Chapter]` dataclass (`title`, `script`, `quotes`)
- Zero insights: raise `NoHighlightsFound(reason)` — not empty list
- Word count breach (>1500): raise `LLMFailed(reason)` — treat as bad LLM response, allow retry
- Too many chapters (>5): raise `LLMFailed(reason)`
- Cache path: `./tmp/{url_hash}_chapters.json`; check before LLM calls, write after success
- Prompts instruct LLM to return JSON only; parse failures raise `LLMFailed`

## Open questions
- None

## Inputs
- `transcript: str` — full transcript text (from `transcribe()["text"]`)
- `url_hash: str` — 16-char hex SHA-256 prefix of URL; used as cache key

## Outputs
- `list[Chapter]` — validated, 1–5 chapters, ≤1500 words total across all `script` fields

## Files
- `briefcast/models.py`: create — `Chapter` dataclass
- `briefcast/tools/extractor.py`: create — two-call extraction, validation, cache

## Data contracts

**`Chapter` dataclass (`briefcast/models.py`):**
- `title: str` — short chapter title
- `script: str` — spoken content for TTS (≤2500 chars per chapter enforced in Phase 3)
- `quotes: list[str]` — verbatim transcript excerpts this chapter is grounded in

**`extract(transcript: str, url_hash: str) -> list[Chapter]`**
- Raises `NoHighlightsFound(reason)` when LLM returns no quotes or no chapters
- Raises `LLMFailed(reason)` on JSON parse failure, >5 chapters, or >1500 total words

**Cache JSON schema** (`./tmp/{url_hash}_chapters.json`):
```
[{"title": str, "script": str, "quotes": [str, ...]}, ...]
```

**Call 1 prompt contract:**
- Input: full transcript text
- Instruction: identify verbatim passages containing concrete actionable recommendations
- Output: JSON array of quote strings; `[]` if none found

**Call 2 prompt contract:**
- Input: JSON array of quotes from Call 1
- Instruction: synthesise 1–5 titled chapters grounded exclusively in provided quotes; combined script ≤1500 words; no fabrication
- Output: JSON array of `{"title", "script", "quotes"}` objects; `[]` if no actionable chapters possible

## Workflow
1. Check `./tmp/{url_hash}_chapters.json`; if exists, deserialise and return
2. Call `call_llm` with Call 1 prompt + transcript
3. Parse Call 1 response as JSON; on failure raise `LLMFailed("Call 1: invalid JSON")`
4. If result is `[]`: raise `NoHighlightsFound("No actionable quotes found")`
5. Call `call_llm` with Call 2 prompt + JSON-serialised quotes
6. Parse Call 2 response as JSON; on failure raise `LLMFailed("Call 2: invalid JSON")`
7. If result is `[]`: raise `NoHighlightsFound("No actionable chapters synthesised")`
8. Validate: `len(chapters) > 5` → raise `LLMFailed`
9. Validate: total word count > 1500 → raise `LLMFailed`
10. Write chapters to `./tmp/{url_hash}_chapters.json`
11. Return `list[Chapter]`

## Failure modes
- Call 1 JSON parse fails: `LLMFailed("Call 1: invalid JSON")`
- Call 2 JSON parse fails: `LLMFailed("Call 2: invalid JSON")`
- Call 1 returns `[]`: `NoHighlightsFound("No actionable quotes found")`
- Call 2 returns `[]`: `NoHighlightsFound("No actionable chapters synthesised")`
- `len(chapters) > 5`: `LLMFailed(f"LLM returned {n} chapters, max is 5")`
- Total words > 1500: `LLMFailed(f"Chapter scripts exceed 1500 words: {n}")`
- `call_llm` raises `LLMFailed`: propagate as-is

## Acceptance criteria
- [ ] `Chapter` dataclass in `briefcast/models.py` with `title`, `script`, `quotes`
- [ ] Cache hit: if `./tmp/{url_hash}_chapters.json` exists, return without LLM calls
- [ ] Cache miss: Call 1 then Call 2 made in order
- [ ] Call 1 `[]` → raises `NoHighlightsFound`
- [ ] Call 2 `[]` → raises `NoHighlightsFound`
- [ ] >5 chapters → raises `LLMFailed`
- [ ] >1500 total words → raises `LLMFailed`
- [ ] JSON parse failure (either call) → raises `LLMFailed`
- [ ] Successful extraction writes JSON to `./tmp/{url_hash}_chapters.json`
- [ ] No external API calls in tests (`call_llm` mocked)

## Out of scope
- Per-chapter character count validation (Phase 3 / TTS step)
- Translation (Phase 4)
- Prompt tuning and quality validation (manual, not code)
