# Step: 2c — Demo Wiring

## Status
ready

## Goal
`python main.py <url>` prints chapters + supporting quotes to stdout via extended pipeline.

## Decisions
- `url_hash` derived in `main.py`: SHA-256 hex of URL, first 16 chars
- `transcript` passed to `extract()` as `transcript_data["text"]` string
- `NoHighlightsFound` → print message, exit 0 (not an error)
- `LLMFailed` → print error message, exit 1
- Print format: human-readable, one block per chapter, quotes listed

## Open questions
- None

## Inputs
- `url: str` from `sys.argv[1]`
- `transcript_data: dict` from existing `transcribe()` call — use `["text"]` field

## Outputs
- Stdout: chapters printed in human-readable format (see below)

## Files
- `main.py`: change — add `url_hash` derivation, `extract()` call, print loop, error handling

## Data contracts

**`url_hash` derivation:**
- SHA-256 hex digest of URL encoded as UTF-8, first 16 characters
- Shared key for transcript cache (`elevenlabs.py` currently uses audio path stem — no change needed) and chapters cache

**Print format per chapter (1-indexed):**
```
=== Chapter N: <title> ===
<script>

Supporting quotes:
  - "<quote>"
```
Blank line between chapters.

**Exit codes:**
- `0` — success or `NoHighlightsFound`
- `1` — `LLMFailed` or other unhandled error

## Workflow
1. Derive `url_hash = hashlib.sha256(url.encode()).hexdigest()[:16]`
2. Call existing `download_audio(url, dev_trim=DEV_TRIM)` → `path`
3. Call existing `transcribe(path)` → `transcript_data`
4. Extract text: `transcript_text = transcript_data["text"]`
5. Call `extract(transcript_text, url_hash)` → `chapters`
6. Print each chapter in format above
7. On `NoHighlightsFound(reason)`: print `f"No highlights found: {reason}"`, exit 0
8. On `LLMFailed(reason)`: print `f"Extraction failed: {reason}"`, exit 1

## Failure modes
- `NoHighlightsFound`: print reason, exit 0
- `LLMFailed`: print reason, exit 1
- `transcript_data` missing `"text"` key: raises `KeyError` — surfaces as unhandled (spec gap to revisit if it occurs)

## Acceptance criteria
- [ ] `python main.py <url>` prints 1–5 chapters with title, script, and quotes
- [ ] Second run uses cached chapters (no LLM call — verify via `./tmp/` file presence)
- [ ] `NoHighlightsFound` prints informative message, exits 0
- [ ] `LLMFailed` prints error, exits 1
- [ ] Existing download + transcription behaviour unchanged

## Out of scope
- Output language argument (Phase 4)
- File output (Phase 3)
- Removing `DEV_TRIM` flag (Phase 5 cleanup)
