# Phase 5: Hardening — Design Spec

## Overview

Harden Briefcast pipeline for production-quality reliability: shared retry utility, complete error taxonomy, proactive ElevenLabs quota checks, CLI cleanup, and README improvements.

## 1. Shared Retry Utility

**File:** `briefcast/retry.py`

```python
def retry_call(
    fn: Callable[[], T],
    retryable_exc: tuple[type[Exception], ...],
    *,
    waits: list[int] = [5, 15, 30],
    on_retry: Callable[[int, int, Exception], None] | None = None,
) -> T:
```

Behavior:
- Executes `fn()` up to `1 + len(waits)` times (4 by default)
- First attempt immediate, then waits `[5, 15, 30]` seconds between retries
- Only catches exceptions matching `retryable_exc`; all others propagate immediately
- Calls `on_retry(attempt, wait, error)` before each retry for logging
- After exhaustion, raises the last caught exception

Replaces identical retry loops in:
- `llm.py` — retries on any exception (LiteLLM has no common error base)
- `elevenlabs.py` transcribe — retries on `ApiError` (non-quota) and `ConnectionError`/`TimeoutError`
- `elevenlabs.py` TTS — same as transcribe
- `youtube.py` — new: retries on `DownloadFailed`

Each caller keeps its own `on_retry` callback for component-specific log messages (e.g., `[TTS] retrying...`).

Special case for ElevenLabs: `QuotaExceeded` must propagate immediately even though it's derived from catching `ApiError`. The `_is_quota_exceeded()` check stays in `elevenlabs.py` — callers wrap the ElevenLabs call in a function that checks quota before re-raising as retryable.

## 2. Error Taxonomy Completion

**File:** `briefcast/errors.py`

Add two missing error classes:

```python
class InvalidURL(ValueError):
    """Malformed or non-YouTube URL — non-retryable."""

class DownloadFailed(Exception):
    """yt-dlp download error — retryable."""
```

**File:** `briefcast/tools/youtube.py`

Changes:
- Add URL validation before download: must match YouTube domains (`youtube.com`, `youtu.be`, `m.youtube.com`). Raise `InvalidURL` for anything else.
- Replace `ValueError` raises with `DownloadFailed`
- Add retry via `retry_call()` around the yt-dlp download (not the info extraction — only the actual download)

**File:** `main.py`

- Catch `InvalidURL` and `DownloadFailed` with appropriate exit messages

## 3. Proactive Quota Check

**File:** `briefcast/tools/elevenlabs.py`

New function:

```python
def check_quota(estimated_chars: int) -> None:
    """Raise QuotaExceeded if estimated_chars exceeds remaining ElevenLabs quota."""
```

Implementation:
- Call ElevenLabs `GET /v1/user/subscription` via the SDK
- Compute `remaining = character_limit - character_count`
- If `estimated_chars > remaining`, raise `QuotaExceeded` with message showing needed vs available

**File:** `main.py`

Call timing — after extraction, before TTS:
1. Sum all chapter spoken characters: `sum(len(c.title) + len(c.script) for c in chapters)`
2. Call `check_quota(total_chars)`
3. If passes, proceed to TTS

Transcription quota is not checked proactively (small relative to TTS, and we can't estimate transcript size before downloading).

## 4. CLI Cleanup: `--trim N`

**File:** `main.py`

- Remove `DEV_TRIM = True` constant
- Add `--trim` argument: `parser.add_argument("--trim", type=int, default=None, metavar="SECONDS", help="Trim input audio to N seconds (for development)")`
- Pass `trim_seconds=args.trim` to `download_audio()`

**File:** `briefcast/tools/youtube.py`

- Rename `dev_trim: bool` parameter to `trim_seconds: int | None = None`
- Trim only when `trim_seconds` is not None
- Use provided value instead of hardcoded `_DEV_TRIM_SECONDS`
- Remove `_DEV_TRIM_SECONDS` constant

## 5. README Update

**File:** `README.md`

Add sections:
- **What it does**: 2-3 sentence project description
- **Output format**: AAC-LC, 128 kbps, 44.1 kHz, .m4a, -16 LUFS loudness normalization
- **Language support**: input (EN/PL/DE auto-detected), output (`--lang EN|PL|DE`)
- **Development flags**: `--trim 120` for faster dev iteration
- **Environment variables**: full table (ELEVENLABS_API_KEY, OPENAI_API_KEY, LLM_MODEL, ELEVENLABS_VOICE_EN/PL/DE)
- **Troubleshooting**: QuotaExceeded, InvalidURL, DownloadFailed, common ffmpeg issues

## 6. Caching Audit

Current caching is correct. Verified:
- Audio download: cached by filename in `tmp/<hash>/`
- Transcript: `<stem>.transcript.json` next to audio file
- Chapters: `tmp/<hash>/chapters_{lang}.json` — language-keyed
- TTS: `tmp/<hash>/ch_{i}_{lang}.mp3` — language-keyed
- Final output: `tmp/<hash>/output_{lang}.m4a` — language-keyed

No changes needed. Cache isolation per language is already implemented.

## Test Impact

- `test_llm.py`: update to use `retry_call` (or mock it)
- `test_elevenlabs.py`: update retry tests, add `check_quota` tests
- `test_youtube.py`: add `InvalidURL` tests, `DownloadFailed` retry tests, `--trim N` tests, remove `DEV_TRIM` tests
- `test_main.py`: update for new error handling, `--trim` flag
- New: `test_retry.py` for shared retry utility

## Out of Scope

- Long transcript handling (Phase 6)
- New output languages
- Web UI
- Paid tier features
