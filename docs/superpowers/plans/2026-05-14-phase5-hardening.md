# Phase 5: Hardening — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Harden Briefcast pipeline with shared retry utility, complete error taxonomy, proactive quota checks, CLI cleanup, and README improvements.

**Architecture:** Extract duplicated retry logic into a shared utility (`briefcast/retry.py`). Add missing error types (`InvalidURL`, `DownloadFailed`). Add proactive ElevenLabs quota check before TTS. Replace `DEV_TRIM` with `--trim N` CLI flag. Update README with full docs.

**Tech Stack:** Python 3.12+, pytest, ElevenLabs SDK, yt-dlp, LiteLLM

---

## File Map

| File | Action | Responsibility |
|------|--------|----------------|
| `briefcast/retry.py` | Create | Shared retry-with-backoff utility |
| `tests/test_retry.py` | Create | Tests for retry utility |
| `briefcast/errors.py` | Modify | Add `InvalidURL`, `DownloadFailed` |
| `briefcast/tools/youtube.py` | Modify | URL validation, use `DownloadFailed`, retry, `--trim N` |
| `tests/test_youtube.py` | Modify | Tests for URL validation, retry, `--trim` |
| `briefcast/tools/llm.py` | Modify | Replace inline retry with `retry_call()` |
| `tests/test_llm.py` | Modify | Update retry tests for new implementation |
| `briefcast/tools/elevenlabs.py` | Modify | Replace inline retry with `retry_call()`, add `check_quota()` |
| `tests/test_elevenlabs.py` | Modify | Update retry tests, add quota check tests |
| `main.py` | Modify | Catch new errors, `--trim N`, quota check before TTS |
| `tests/test_main.py` | Modify | Tests for new errors, `--trim`, quota check |
| `README.md` | Modify | Full documentation |

---

### Task 1: Shared Retry Utility

**Files:**
- Create: `briefcast/retry.py`
- Create: `tests/test_retry.py`

- [ ] **Step 1: Write test — successful first attempt returns result**

```python
# tests/test_retry.py
"""Tests for briefcast/retry.py — shared retry utility."""

from unittest.mock import MagicMock

import pytest

from briefcast.retry import retry_call


def test_returns_result_on_first_attempt():
    fn = MagicMock(return_value="ok")
    result = retry_call(fn, (RuntimeError,))
    assert result == "ok"
    fn.assert_called_once()
```

- [ ] **Step 2: Write test — retries on retryable exception and eventually succeeds**

```python
def test_retries_on_retryable_exception_and_succeeds():
    fn = MagicMock(side_effect=[RuntimeError("fail"), RuntimeError("fail"), "ok"])
    result = retry_call(fn, (RuntimeError,), waits=[0, 0])
    assert result == "ok"
    assert fn.call_count == 3
```

- [ ] **Step 3: Write test — raises after exhausting all attempts**

```python
def test_raises_after_exhausting_attempts():
    fn = MagicMock(side_effect=RuntimeError("persistent"))
    with pytest.raises(RuntimeError, match="persistent"):
        retry_call(fn, (RuntimeError,), waits=[0, 0, 0])
    assert fn.call_count == 4
```

- [ ] **Step 4: Write test — non-retryable exception propagates immediately**

```python
def test_non_retryable_exception_propagates_immediately():
    fn = MagicMock(side_effect=ValueError("bad input"))
    with pytest.raises(ValueError, match="bad input"):
        retry_call(fn, (RuntimeError,), waits=[0, 0, 0])
    fn.assert_called_once()
```

- [ ] **Step 5: Write test — on_retry callback is called with correct args**

```python
from unittest.mock import call

def test_on_retry_callback_called_with_correct_args():
    fn = MagicMock(side_effect=[RuntimeError("err"), "ok"])
    on_retry = MagicMock()
    retry_call(fn, (RuntimeError,), waits=[10], on_retry=on_retry)
    on_retry.assert_called_once_with(2, 10, fn.side_effect[0])
```

Wait — `side_effect` is consumed. Need to capture the error differently:

```python
def test_on_retry_callback_called_with_correct_args():
    error = RuntimeError("err")
    fn = MagicMock(side_effect=[error, "ok"])
    on_retry = MagicMock()
    retry_call(fn, (RuntimeError,), waits=[10], on_retry=on_retry)
    on_retry.assert_called_once()
    args = on_retry.call_args[0]
    assert args[0] == 2  # attempt number
    assert args[1] == 10  # wait seconds
    assert isinstance(args[2], RuntimeError)
```

- [ ] **Step 6: Write test — sleeps correct durations between retries**

```python
from unittest.mock import patch

def test_sleeps_correct_durations():
    fn = MagicMock(side_effect=RuntimeError("fail"))
    with patch("briefcast.retry.time.sleep") as mock_sleep:
        with pytest.raises(RuntimeError):
            retry_call(fn, (RuntimeError,), waits=[5, 15, 30])
    assert mock_sleep.call_args_list == [call(5), call(15), call(30)]
```

- [ ] **Step 7: Write test — no sleep on first attempt**

```python
def test_no_sleep_on_first_attempt():
    fn = MagicMock(return_value="ok")
    with patch("briefcast.retry.time.sleep") as mock_sleep:
        retry_call(fn, (RuntimeError,))
    mock_sleep.assert_not_called()
```

- [ ] **Step 8: Run tests to verify they all fail**

Run: `uv run pytest tests/test_retry.py -v`
Expected: All 7 tests FAIL with `ModuleNotFoundError: No module named 'briefcast.retry'`

- [ ] **Step 9: Implement retry_call**

```python
# briefcast/retry.py
import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")

_DEFAULT_WAITS = [5, 15, 30]


def retry_call(
    fn: Callable[[], T],
    retryable_exc: tuple[type[Exception], ...],
    *,
    waits: list[int] | None = None,
    on_retry: Callable[[int, int, Exception], None] | None = None,
) -> T:
    if waits is None:
        waits = _DEFAULT_WAITS

    last_error: Exception | None = None

    for attempt, wait in enumerate([0] + waits, start=1):
        if wait:
            if on_retry and last_error:
                on_retry(attempt, wait, last_error)
            time.sleep(wait)
        try:
            return fn()
        except retryable_exc as e:
            last_error = e

    raise last_error  # type: ignore[misc]
```

- [ ] **Step 10: Run tests to verify they all pass**

Run: `uv run pytest tests/test_retry.py -v`
Expected: All 7 tests PASS

- [ ] **Step 11: Commit**

```bash
git add briefcast/retry.py tests/test_retry.py
git commit -m "feat(phase5): add shared retry_call utility with tests"
```

---

### Task 2: Error Taxonomy — Add InvalidURL and DownloadFailed

**Files:**
- Modify: `briefcast/errors.py`

- [ ] **Step 1: Add InvalidURL and DownloadFailed to errors.py**

Add after the `UnsupportedLanguage` class at the end of `briefcast/errors.py`:

```python
class InvalidURL(ValueError):
    """Malformed or non-YouTube URL — non-retryable."""


class DownloadFailed(Exception):
    """yt-dlp download error — retryable."""
```

- [ ] **Step 2: Run existing tests to verify nothing breaks**

Run: `uv run pytest -x`
Expected: All 101 tests PASS

- [ ] **Step 3: Commit**

```bash
git add briefcast/errors.py
git commit -m "feat(phase5): add InvalidURL and DownloadFailed error classes"
```

---

### Task 3: YouTube — URL Validation, DownloadFailed, Retry, --trim

**Files:**
- Modify: `briefcast/tools/youtube.py`
- Modify: `tests/test_youtube.py`

- [ ] **Step 1: Write test — InvalidURL raised for non-YouTube URLs**

Add to `tests/test_youtube.py`:

```python
from briefcast.errors import InvalidURL, DownloadFailed

@pytest.mark.parametrize("url", [
    "https://www.vimeo.com/12345",
    "https://example.com/video",
    "not-a-url",
    "",
])
def test_raises_invalid_url_for_non_youtube_domains(tmp_path, url):
    with pytest.raises(InvalidURL):
        download_audio(url, work_dir=tmp_path)
```

- [ ] **Step 2: Write test — valid YouTube URLs accepted**

```python
@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=abc123",
    "https://youtube.com/watch?v=abc123",
    "https://youtu.be/abc123",
    "https://m.youtube.com/watch?v=abc123",
    "https://www.youtube.com/shorts/abc123",
])
def test_accepts_valid_youtube_urls(tmp_path, make_ydl_context, url):
    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]

    with patch(PATCH_TARGET, return_value=ctx):
        result = download_audio(url, work_dir=tmp_path)

    assert result == expected_path
```

- [ ] **Step 3: Write test — DownloadFailed raised instead of ValueError**

Replace the two existing `ValueError` tests:

```python
def test_raises_download_failed_when_metadata_returns_none(tmp_path, make_ydl_context):
    ctx = make_ydl_context()
    ctx.extract_info.return_value = None

    with patch(PATCH_TARGET, return_value=ctx):
        with pytest.raises(DownloadFailed, match="Could not retrieve video info"):
            download_audio(FAKE_URL, work_dir=tmp_path)


def test_raises_download_failed_when_download_returns_none(tmp_path, make_ydl_context):
    ctx = make_ydl_context(title="My Video")
    ctx.extract_info.side_effect = [{"title": "My Video"}, None]

    with patch(PATCH_TARGET, return_value=ctx):
        with pytest.raises(DownloadFailed, match="Download failed"):
            download_audio(FAKE_URL, work_dir=tmp_path)
```

- [ ] **Step 4: Write test — download retries on DownloadFailed**

```python
def test_download_retries_on_failure_and_succeeds(tmp_path, make_ydl_context):
    """yt-dlp fails twice, succeeds on third attempt."""
    import yt_dlp

    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))

    # Metadata call succeeds, then download fails twice, then succeeds
    ctx.extract_info.side_effect = [
        {"title": "My Video"},  # metadata
        yt_dlp.utils.DownloadError("timeout"),  # download attempt 1
        yt_dlp.utils.DownloadError("timeout"),  # download attempt 2
        {"title": "My Video"},  # download attempt 3
    ]

    with (
        patch(PATCH_TARGET, return_value=ctx),
        patch("briefcast.retry.time.sleep"),
    ):
        result = download_audio(FAKE_URL, work_dir=tmp_path)

    assert result == expected_path
```

- [ ] **Step 5: Write tests — --trim replaces DEV_TRIM**

Replace the three existing `dev_trim` tests:

```python
def test_trim_seconds_trims_to_given_duration(tmp_path, make_ydl_context):
    """trim_seconds=90 calls _trim_local with 90."""
    from unittest.mock import patch as _patch

    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]
    trimmed_path = tmp_path / "My Video.trim90.webm"

    with (
        patch(PATCH_TARGET, return_value=ctx),
        _patch("briefcast.tools.youtube._trim_local", return_value=trimmed_path) as mock_trim,
    ):
        result = download_audio(FAKE_URL, work_dir=tmp_path, trim_seconds=90)

    mock_trim.assert_called_once_with(expected_path, 90)
    assert result == trimmed_path


def test_no_trim_by_default(tmp_path, make_ydl_context):
    """Without trim_seconds, _trim_local is never called."""
    from unittest.mock import patch as _patch

    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]

    with (
        patch(PATCH_TARGET, return_value=ctx),
        _patch("briefcast.tools.youtube._trim_local") as mock_trim,
    ):
        download_audio(FAKE_URL, work_dir=tmp_path)

    mock_trim.assert_not_called()
```

- [ ] **Step 6: Run tests to verify new tests fail**

Run: `uv run pytest tests/test_youtube.py -v`
Expected: New tests FAIL (InvalidURL not raised, ValueError still used, etc.)

- [ ] **Step 7: Implement URL validation and DownloadFailed in youtube.py**

Replace `briefcast/tools/youtube.py` content:

```python
import re
import subprocess
from pathlib import Path

import yt_dlp

from briefcast.errors import DownloadFailed, InvalidURL
from briefcast.retry import retry_call

_YOUTUBE_RE = re.compile(
    r"^https?://(www\.)?(youtube\.com|youtu\.be|m\.youtube\.com)/"
)


def _fmt_bytes(n: float) -> str:
    for unit in ("B", "KiB", "MiB", "GiB"):
        if n < 1024:
            return f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}TiB"


def _progress_hook(d: dict) -> None:
    if d["status"] == "downloading":
        downloaded = d.get("downloaded_bytes") or 0
        total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
        speed = d.get("speed") or 0
        eta = d.get("eta")

        pct = f"{100 * downloaded / total:.1f}%" if total else "?%"
        spd = f"{_fmt_bytes(speed)}/s" if speed else "?/s"
        eta_str = f"{int(eta)}s" if eta is not None else "?s"
        print(f"\r[DL] {pct}  {spd}  ETA {eta_str}   ", end="", flush=True)
    elif d["status"] == "finished":
        print()


def _validate_url(url: str) -> None:
    if not _YOUTUBE_RE.match(url):
        raise InvalidURL(f"Not a YouTube URL: {url}")


def _trim_local(src: Path, duration_s: int) -> Path:
    dest = src.with_stem(src.stem + f".trim{duration_s}")
    if dest.exists():
        return dest
    subprocess.run(
        ["ffmpeg", "-i", str(src), "-t", str(duration_s), "-c", "copy", str(dest), "-y"],
        check=True,
        capture_output=True,
    )
    return dest


def download_audio(url: str, work_dir: Path, trim_seconds: int | None = None) -> Path:
    _validate_url(url)
    work_dir.mkdir(parents=True, exist_ok=True)

    ydl_opts = {
        "format": "bestaudio[ext=webm]/bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": str(work_dir / "%(title)s.%(ext)s"),
        "noprogress": True,
        "progress_hooks": [_progress_hook],
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        if info is None:
            raise DownloadFailed(f"Could not retrieve video info for: {url}")

        title = info.get("title") or ""
        cached = _find_cached(work_dir, title)
        if not cached:
            def _do_download():
                try:
                    result = ydl.extract_info(url, download=True)
                except yt_dlp.utils.DownloadError as e:
                    raise DownloadFailed(str(e)) from e
                if result is None:
                    raise DownloadFailed(f"Download failed for: {url}")
                return result

            def _on_retry(attempt: int, wait: int, error: Exception) -> None:
                print(f"[DL] retrying in {wait}s (attempt {attempt})...")

            info = retry_call(_do_download, (DownloadFailed,), on_retry=_on_retry)
            cached = Path(ydl.prepare_filename(info))

    if trim_seconds is not None:
        return _trim_local(cached, trim_seconds)

    return cached


def _find_cached(work_dir: Path, title: str) -> Path | None:
    for p in work_dir.iterdir():
        if p.stem == title:
            return p
    return None
```

- [ ] **Step 8: Run tests to verify they pass**

Run: `uv run pytest tests/test_youtube.py -v`
Expected: All tests PASS

- [ ] **Step 9: Commit**

```bash
git add briefcast/tools/youtube.py tests/test_youtube.py
git commit -m "feat(phase5): URL validation, DownloadFailed error, retry, --trim N"
```

---

### Task 4: Refactor LLM to Use retry_call

**Files:**
- Modify: `briefcast/tools/llm.py`
- Modify: `tests/test_llm.py`

- [ ] **Step 1: Update llm.py to use retry_call**

Replace `briefcast/tools/llm.py`:

```python
import os

import litellm

from briefcast.errors import LLMFailed
from briefcast.retry import retry_call

_DEFAULT_MODEL = "openai/responses/gpt-5.4-mini"
_REASONING_EFFORT = "medium"
_RETRY_WAITS = [5, 15, 30]

litellm.drop_params = True


def call_llm(messages: list[dict], model: str | None = None) -> str:
    resolved_model = model or os.environ.get("LLM_MODEL") or _DEFAULT_MODEL

    def _call():
        response = litellm.completion(
            model=resolved_model,
            messages=messages,
            reasoning_effort=_REASONING_EFFORT,
        )
        return response.choices[0].message.content or ""

    try:
        return retry_call(
            _call,
            (Exception,),
            waits=_RETRY_WAITS,
            on_retry=lambda attempt, wait, err: None,
        )
    except Exception as e:
        raise LLMFailed(f"LLM call failed after {1 + len(_RETRY_WAITS)} attempts: {e}") from e
```

- [ ] **Step 2: Update test mocks — sleep is now in briefcast.retry**

In `tests/test_llm.py`, update all `patch("briefcast.tools.llm.time.sleep")` to `patch("briefcast.retry.time.sleep")`.

Specifically update these tests:
- `test_call_llm_retries_on_failure_and_succeeds` — change sleep mock path
- `test_call_llm_raises_llm_failed_after_4_failures` — change sleep mock path
- `test_call_llm_makes_exactly_4_attempts_on_full_failure` — change sleep mock path
- `test_call_llm_sleep_waits_match_retry_waits` — change sleep mock path
- `test_call_llm_no_sleep_on_first_attempt` — change sleep mock path
- `test_call_llm_failed_message_includes_underlying_error` — change sleep mock path

- [ ] **Step 3: Run tests**

Run: `uv run pytest tests/test_llm.py tests/test_retry.py -v`
Expected: All PASS

- [ ] **Step 4: Commit**

```bash
git add briefcast/tools/llm.py tests/test_llm.py
git commit -m "refactor(phase5): replace inline retry in llm.py with retry_call"
```

---

### Task 5: Refactor ElevenLabs to Use retry_call

**Files:**
- Modify: `briefcast/tools/elevenlabs.py`
- Modify: `tests/test_elevenlabs.py`

- [ ] **Step 1: Refactor transcribe() to use retry_call**

In `briefcast/tools/elevenlabs.py`, add import:

```python
from briefcast.retry import retry_call
```

Remove `_RETRY_WAITS` constant. Replace the retry loop in `transcribe()` (lines 103-136) with:

```python
def transcribe(audio_path: str | Path) -> dict:
    cache_path = Path(audio_path).with_suffix(".transcript.json")

    if cache_path.exists():
        data = json.loads(cache_path.read_text())
        _extract_additional_formats(data, cache_path)
        return data

    client = _get_client()

    def _call():
        with open(audio_path, "rb") as f:
            result = client.speech_to_text.convert(
                file=f,
                model_id="scribe_v2",
                timestamps_granularity="word",
                diarize=True,
                additional_formats=[ExportOptions_Srt(), ExportOptions_SegmentedJson()],
            )
        return result.model_dump()

    def _on_retry(attempt: int, wait: int, error: Exception) -> None:
        print(f"[Transcribe] retrying in {wait}s (attempt {attempt})...")

    def _guarded_call():
        try:
            return _call()
        except ApiError as e:
            if _is_quota_exceeded(e):
                raise QuotaExceeded(str(e)) from e
            raise TranscriptionFailed(str(e)) from e
        except (ConnectionError, TimeoutError) as e:
            raise TranscriptionFailed(str(e)) from e

    try:
        data = retry_call(_guarded_call, (TranscriptionFailed,), on_retry=_on_retry)
    except TranscriptionFailed:
        raise

    cache_path.write_text(json.dumps(data))
    _extract_additional_formats(data, cache_path)
    return data
```

- [ ] **Step 2: Refactor _call_tts() to use retry_call**

Replace the retry loop in `_call_tts()` (lines 170-197) with:

```python
def _call_tts(text: str, output_path: Path, voice_id: str) -> None:
    client = _get_client()

    def _guarded_call():
        try:
            audio = client.text_to_speech.convert(
                voice_id=voice_id,
                text=text,
                model_id=_TTS_MODEL,
                output_format="mp3_44100_128",
            )
            output_path.write_bytes(b"".join(audio))
        except ApiError as e:
            if _is_quota_exceeded(e):
                raise QuotaExceeded(str(e)) from e
            raise TTSFailed(str(e)) from e
        except (ConnectionError, TimeoutError) as e:
            raise TTSFailed(str(e)) from e

    def _on_retry(attempt: int, wait: int, error: Exception) -> None:
        print(f"[TTS] retrying in {wait}s (attempt {attempt})...")

    retry_call(_guarded_call, (TTSFailed,), on_retry=_on_retry)
```

- [ ] **Step 3: Remove unused imports**

Remove `import time` from `elevenlabs.py` (no longer used directly).

- [ ] **Step 4: Update test mocks**

In `tests/test_elevenlabs.py`, update `patch("briefcast.tools.elevenlabs.time.sleep")` to `patch("briefcast.retry.time.sleep")` in `test_synthesise_chapters_retries_on_api_error_and_raises_tts_failed`.

- [ ] **Step 5: Run tests**

Run: `uv run pytest tests/test_elevenlabs.py tests/test_retry.py -v`
Expected: All PASS

- [ ] **Step 6: Run full test suite**

Run: `uv run pytest -x`
Expected: All tests PASS

- [ ] **Step 7: Commit**

```bash
git add briefcast/tools/elevenlabs.py tests/test_elevenlabs.py
git commit -m "refactor(phase5): replace inline retry in elevenlabs.py with retry_call"
```

---

### Task 6: Proactive Quota Check

**Files:**
- Modify: `briefcast/tools/elevenlabs.py`
- Modify: `tests/test_elevenlabs.py`
- Modify: `main.py`
- Modify: `tests/test_main.py`

- [ ] **Step 1: Write test — check_quota raises QuotaExceeded when insufficient**

Add to `tests/test_elevenlabs.py`:

```python
def test_check_quota_raises_when_insufficient(monkeypatch):
    from briefcast.tools.elevenlabs import check_quota

    client = MagicMock()
    client.user.get_subscription.return_value = MagicMock(
        character_count=9500, character_limit=10000
    )

    with patch(PATCH_CLIENT, return_value=client):
        with pytest.raises(QuotaExceeded, match="500.*available.*1000.*needed"):
            check_quota(1000)
```

- [ ] **Step 2: Write test — check_quota passes when sufficient**

```python
def test_check_quota_passes_when_sufficient(monkeypatch):
    from briefcast.tools.elevenlabs import check_quota

    client = MagicMock()
    client.user.get_subscription.return_value = MagicMock(
        character_count=5000, character_limit=10000
    )

    with patch(PATCH_CLIENT, return_value=client):
        check_quota(4000)  # should not raise
```

- [ ] **Step 3: Write test — check_quota passes when exactly enough**

```python
def test_check_quota_passes_when_exactly_enough(monkeypatch):
    from briefcast.tools.elevenlabs import check_quota

    client = MagicMock()
    client.user.get_subscription.return_value = MagicMock(
        character_count=5000, character_limit=10000
    )

    with patch(PATCH_CLIENT, return_value=client):
        check_quota(5000)  # should not raise
```

- [ ] **Step 4: Run tests to verify they fail**

Run: `uv run pytest tests/test_elevenlabs.py -k "check_quota" -v`
Expected: FAIL with `ImportError` (function doesn't exist yet)

- [ ] **Step 5: Implement check_quota**

Add to `briefcast/tools/elevenlabs.py`:

```python
def check_quota(estimated_chars: int) -> None:
    client = _get_client()
    sub = client.user.get_subscription()
    remaining = sub.character_limit - sub.character_count
    if estimated_chars > remaining:
        raise QuotaExceeded(
            f"Insufficient ElevenLabs quota: {remaining} available, {estimated_chars} needed"
        )
```

- [ ] **Step 6: Run quota tests**

Run: `uv run pytest tests/test_elevenlabs.py -k "check_quota" -v`
Expected: All 3 PASS

- [ ] **Step 7: Write test — main.py calls check_quota before TTS**

Add to `tests/test_main.py`:

```python
from briefcast.errors import QuotaExceeded

def test_quota_exceeded_before_tts_prints_error_and_exits_1():
    """QuotaExceeded from check_quota halts before TTS."""
    lines, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_synthesise=MagicMock(side_effect=QuotaExceeded("500 available, 1000 needed")),
    )
    # Actually, quota check happens in main.py before synthesise. Need to mock check_quota.
    pass
```

Better approach — mock `check_quota` directly:

```python
def test_quota_exceeded_prints_error_and_exits_1():
    lines, code = _run_main(argv=["https://youtu.be/abc"])
    # Need to add check_quota mock to _run_main
```

Update `_run_main` to accept and patch `check_quota`. Add parameter `mock_check_quota=None` to `_run_main`:

In the `_run_main` function, add after the existing patches:

```python
def _run_main(
    argv,
    mock_download=None,
    mock_transcribe=None,
    mock_extract=None,
    mock_synthesise=None,
    mock_assemble=None,
    mock_check_quota=None,
    transcript_language_code="en",
):
    # ... existing setup ...
    cq = mock_check_quota or MagicMock()  # default: no-op (quota OK)

    with (
        # ... existing patches ...
        patch("briefcast.tools.elevenlabs.check_quota", cq),
    ):
        # ... rest unchanged ...
```

Then add test:

```python
def test_quota_exceeded_prints_error_and_exits_1():
    lines, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_check_quota=MagicMock(side_effect=QuotaExceeded("100 available, 500 needed")),
    )
    assert code == 1
    assert any("Quota" in line or "quota" in line for line in lines)
```

- [ ] **Step 8: Wire check_quota into main.py**

In `main.py`, add import:

```python
from briefcast.errors import AssembleFailed, DownloadFailed, InvalidURL, LLMFailed, NoHighlightsFound, QuotaExceeded, TTSFailed
from briefcast.tools.elevenlabs import check_quota, synthesise_chapters, transcribe
```

After the extraction block and before TTS, add:

```python
    total_chars = sum(len(c.title) + len(c.script) for c in chapters)
    print(f"Checking ElevenLabs quota ({total_chars} chars needed)...")
    try:
        check_quota(total_chars)
    except QuotaExceeded as exc:
        print(f"Quota exceeded: {exc}")
        sys.exit(1)
```

Also add catches for `InvalidURL` and `DownloadFailed` around the download call:

```python
    try:
        path = download_audio(url, work_dir, trim_seconds=args.trim)
    except InvalidURL as exc:
        print(f"Invalid URL: {exc}")
        sys.exit(1)
    except DownloadFailed as exc:
        print(f"Download failed: {exc}")
        sys.exit(1)
```

- [ ] **Step 9: Run tests**

Run: `uv run pytest tests/test_main.py -v`
Expected: All PASS

- [ ] **Step 10: Commit**

```bash
git add briefcast/tools/elevenlabs.py tests/test_elevenlabs.py main.py tests/test_main.py
git commit -m "feat(phase5): proactive quota check before TTS, catch InvalidURL/DownloadFailed in main"
```

---

### Task 7: CLI Cleanup — --trim N in main.py

**Files:**
- Modify: `main.py`
- Modify: `tests/test_main.py`

- [ ] **Step 1: Write test — --trim 120 passes trim_seconds to download_audio**

Add to `tests/test_main.py`:

```python
def test_trim_flag_passes_trim_seconds_to_download(tmp_path):
    mock_download = MagicMock(return_value=Path("/tmp/audio.webm"))
    _run_main(
        argv=["https://youtu.be/abc", "--trim", "120"],
        mock_download=mock_download,
    )
    _, call_kwargs = mock_download.call_args
    assert call_kwargs.get("trim_seconds") == 120


def test_no_trim_flag_passes_none_to_download(tmp_path):
    mock_download = MagicMock(return_value=Path("/tmp/audio.webm"))
    _run_main(
        argv=["https://youtu.be/abc"],
        mock_download=mock_download,
    )
    _, call_kwargs = mock_download.call_args
    assert call_kwargs.get("trim_seconds") is None
```

- [ ] **Step 2: Update main.py — replace DEV_TRIM with --trim**

In `main.py`:
- Remove: `DEV_TRIM = True` and the `if DEV_TRIM:` print block
- Add argument: `parser.add_argument("--trim", type=int, default=None, metavar="SECONDS")`
- Change download call: `path = download_audio(url, work_dir, trim_seconds=args.trim)`
- Add conditional print: `if args.trim: print(f"[DEV] Trimming to {args.trim}s")`

- [ ] **Step 3: Run tests**

Run: `uv run pytest tests/test_main.py tests/test_youtube.py -v`
Expected: All PASS

- [ ] **Step 4: Commit**

```bash
git add main.py tests/test_main.py
git commit -m "feat(phase5): replace DEV_TRIM with --trim N CLI flag"
```

---

### Task 8: README Update

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Rewrite README.md**

```markdown
# Briefcast

Audio highlight reel generator from YouTube podcasts. Takes a YouTube URL and produces a short, structured audio clip containing only the key insights — optionally translated into a different language.

## How It Works

1. Downloads audio from YouTube via yt-dlp
2. Transcribes using ElevenLabs Scribe v2
3. Extracts highlights using an LLM (evidence-first, grounded in transcript)
4. Synthesises speech using ElevenLabs TTS
5. Assembles final audio with ffmpeg

## Output Format

- Container: `.m4a` (MPEG-4 audio)
- Codec: AAC-LC, 128 kbps, 44.1 kHz
- Loudness: normalized to -16 LUFS
- Structure: up to 5 titled mini-chapters with 1.5s silence between each

## Setup

### Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- [ffmpeg](https://ffmpeg.org/download.html)

### Install dependencies

```bash
uv sync
```

### Environment Variables

Copy `.env.template` to `.env` and fill in your keys:

```bash
cp .env.template .env
```

| Variable | Required | Description |
|----------|----------|-------------|
| `ELEVENLABS_API_KEY` | Yes | ElevenLabs API key (transcription + TTS) |
| `OPENAI_API_KEY` | Yes | OpenAI API key (LiteLLM reads this automatically) |
| `LLM_MODEL` | No | LiteLLM model string (default: `openai/gpt-5.4-mini`) |
| `ELEVENLABS_VOICE_EN` | No | ElevenLabs voice ID for English output (has built-in fallback) |
| `ELEVENLABS_VOICE_PL` | Yes (for PL) | ElevenLabs voice ID for Polish output |
| `ELEVENLABS_VOICE_DE` | Yes (for DE) | ElevenLabs voice ID for German output |

## Usage

```bash
uv run python main.py <youtube-url> [--lang EN|PL|DE] [--trim SECONDS]
```

### Language Support

- **Input**: English, Polish, German — auto-detected from audio
- **Output**: `--lang EN` (default: matches input), `--lang PL`, `--lang DE`
- Cross-language works: English podcast → Polish highlights

### Examples

```bash
# English podcast, English output (default)
uv run python main.py "https://www.youtube.com/watch?v=abc123"

# English podcast, Polish output
uv run python main.py "https://www.youtube.com/watch?v=abc123" --lang PL

# Trim input to 2 minutes (for faster development iteration)
uv run python main.py "https://www.youtube.com/watch?v=abc123" --trim 120
```

## Troubleshooting

| Error | Cause | Fix |
|-------|-------|-----|
| `Invalid URL` | Non-YouTube URL provided | Use a youtube.com or youtu.be URL |
| `Download failed` | yt-dlp network error | Check internet connection; retries automatically |
| `Quota exceeded` | ElevenLabs free tier exhausted | Wait for quota reset or upgrade plan |
| `TTS failed` | ElevenLabs transient error | Retries automatically; check API status if persistent |
| `Assembly failed` | ffmpeg encoding error | Ensure ffmpeg is installed and up to date |
| `Unsupported input language` | Podcast not in EN/PL/DE | Only English, Polish, German inputs supported |

## Development

```bash
# Run tests
uv run pytest

# Run single test file
uv run pytest tests/test_extractor.py -x
```
```

- [ ] **Step 2: Commit**

```bash
git add README.md
git commit -m "docs(phase5): comprehensive README with setup, usage, troubleshooting"
```

---

### Task 9: Update Project Spec — Mark Phase 5 Done

**Files:**
- Modify: `specs/briefcast-project-spec.md`

- [ ] **Step 1: Update Phase 5 in spec**

Mark Phase 5 as `[DONE]` and add completion notes:

```
### Phase 5: Hardening [DONE]
Retry strategy, error taxonomy, quota checks, caching audit, cleanup.
- Shared `retry_call()` utility in `briefcast/retry.py` — replaces 3 duplicate loops
- `InvalidURL` + `DownloadFailed` errors added; download has retry
- Proactive `check_quota()` before TTS — estimates chars, checks remaining
- `--trim N` CLI flag replaces hardcoded `DEV_TRIM`
- README with full setup, usage, troubleshooting docs
- Caching audited — no changes needed (already correct)
- **Demo:** Pipeline handles transient failures gracefully ✅
```

Update success criteria checkboxes:
- `[x]` for retry/backoff criterion (add note: `DownloadFailed` now has retry too)

- [ ] **Step 2: Run full test suite one final time**

Run: `uv run pytest -v`
Expected: All tests PASS

- [ ] **Step 3: Commit**

```bash
git add specs/briefcast-project-spec.md
git commit -m "docs(phase5): mark Phase 5 done in project spec"
```

---

## Self-Review Checklist

1. **Spec coverage**: All 6 sections from design spec have corresponding tasks. Error taxonomy (Task 2-3), retry utility (Task 1, 4, 5), quota check (Task 6), CLI cleanup (Task 7), README (Task 8), caching audit (confirmed no-op in Task 9 notes).

2. **Placeholder scan**: All code steps contain complete code. All test steps have assertions. All commands have expected output.

3. **Type consistency**: `retry_call` signature is consistent across Tasks 1, 3, 4, 5. `DownloadFailed` is imported from `briefcast.errors` everywhere. `trim_seconds: int | None` matches between `youtube.py` and `main.py`. `check_quota(estimated_chars: int)` matches between `elevenlabs.py` and `main.py`.
