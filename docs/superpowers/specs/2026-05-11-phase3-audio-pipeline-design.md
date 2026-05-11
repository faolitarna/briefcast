# Phase 3: Audio Pipeline Design

**Date:** 2026-05-11
**Scope:** TTS synthesis, ffmpeg assembly, end-to-end pipeline wiring (EN only)

## Goal

Extend the existing download → transcribe → extract pipeline to produce a playable `.m4a` highlight reel. Phase 3 is EN-only; translation is deferred to Phase 4.

## Working Directory Convention

All intermediate and final outputs for one YouTube URL live in a single subfolder:

```
tmp/<url_hash>/
  audio.mp3          # downloaded audio
  transcript.json    # ElevenLabs Scribe output
  chapters.json      # extracted highlights cache
  ch_0.mp3           # TTS audio, chapter 0
  ch_1.mp3           # TTS audio, chapter 1
  ...
  output.m4a         # final assembled highlight reel
```

`main.py` creates `tmp/<url_hash>/` and passes explicit paths to each tool. Tools do not construct paths internally.

## New Components

### `briefcast/tools/elevenlabs.py` — new function `synthesise()`

`synthesise()` added to `elevenlabs.py` (all ElevenLabs calls live in one file per AGENTS.md "one file per service" rule). Shares existing client init, `_is_quota_exceeded`, and `_RETRY_WAITS`.

**Function:** `synthesise(chapters: list[Chapter], work_dir: Path) -> list[Path]`

- Iterates chapters in order; produces `work_dir/ch_<N>.mp3` per chapter
- TTS text per chapter: `f"{chapter.title}\n\n{chapter.script}"` (one combined call)
- Skips API call if cache file already exists
- Validates combined text ≤ 2,500 chars before calling API; raises `TTSFailed` immediately if exceeded (not retryable — indicates a prompt/validation bug upstream)
- Voice ID: `Z3R5wn05IrDiVCyEkUrK`, model: `eleven_multilingual_v2`
- Retries transient API errors using same `[5, 15, 30]` second backoff as `transcribe()`
- Raises `TTSFailed` after 4 failed attempts
- Returns `list[Path]` of MP3 files in chapter order

### `briefcast/tools/ffmpeg.py`

**Function:** `assemble(audio_paths: list[Path], output_path: Path) -> Path`

- Concatenates chapter MP3s with 1.5s silence between each chapter using ffmpeg `concat` filter
- Applies `loudnorm` filter to normalize to -16 LUFS
- Encodes as AAC-LC, 128 kbps, 44.1 kHz into `.m4a` container
- Non-retryable: any ffmpeg non-zero exit raises `AssembleFailed`
- Returns `output_path`

### `briefcast/errors.py` additions

```python
class TTSFailed(Exception):
    """ElevenLabs TTS error — retryable (except char limit violations)."""

class AssembleFailed(Exception):
    """ffmpeg encoding error — non-retryable."""
```

## Refactors to Existing Tools

| Tool | Change |
|------|--------|
| `youtube.py` / `download_audio()` | Accept `work_dir: Path`; return path within it |
| `elevenlabs.py` / `transcribe()` | No change — already derives transcript path from audio path |
| `extractor.py` / `extract()` | Accept `cache_path: Path` instead of constructing internally |

## `main.py` Pipeline

```python
work_dir = Path("tmp") / url_hash
work_dir.mkdir(parents=True, exist_ok=True)

audio_path = download_audio(url, work_dir, dev_trim=DEV_TRIM)
transcript = transcribe(audio_path)
chapters = extract(transcript["text"], work_dir / "chapters.json")
chapter_paths = synthesise(chapters, work_dir)
output_path = assemble(chapter_paths, work_dir / "output.m4a")
print(f"Done: {output_path}")
```

Error handling additions:
```python
except TTSFailed as exc:
    print(f"TTS failed: {exc}")
    sys.exit(1)
except AssembleFailed as exc:
    print(f"Assembly failed: {exc}")
    sys.exit(1)
```

## Error Taxonomy

| Error | Retryable | Trigger |
|-------|-----------|---------|
| `TTSFailed` | Yes (transient API) | ElevenLabs API error |
| `TTSFailed` | No (char limit) | Combined text > 2,500 chars |
| `AssembleFailed` | No | ffmpeg non-zero exit |

## Testing

All tests mock external APIs — no real calls.

- `tests/test_elevenlabs.py` (new — covers synthesise)
  - Happy path: synthesise returns list of MP3 paths
  - Cache hit: API not called when `ch_N.mp3` exists
  - Char limit exceeded: raises `TTSFailed` without calling API
  - API error after 4 attempts: raises `TTSFailed`
- `tests/test_ffmpeg.py`
  - Happy path: mock subprocess, verify ffmpeg called with correct args, returns output path
  - Non-zero exit: raises `AssembleFailed`
- `tests/test_main.py`
  - Extend existing end-to-end mock to include `synthesise` and `assemble`
- `tests/test_youtube.py` / `tests/test_main.py`
  - Update for new `work_dir` param on `download_audio` and `cache_path` param on `extract`

## Out of Scope

- Translation (Phase 4)
- Non-English voices
- Quota proactive checks for TTS (Phase 5)
- Streaming or real-time processing
