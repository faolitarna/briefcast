# Logging Design

**Date:** 2026-05-14  
**Branch:** feat/logging

## Problem

All pipeline output uses raw `print()` scattered across `cli.py`, `elevenlabs.py`, and `youtube.py`. No level control, no consistent format, no way to silence noise or enable debug detail without editing code.

## Goals

- Replace all `print()` with standard Python `logging`
- Level control via `LOG_LEVEL` in `.env` (default: `INFO`)
- Timestamp + level + message format rendered by Rich
- Progress bars for long-running stages: download, transcription, TTS synthesis
- Document `--trim` as a first-class CLI flag (remove `[DEV]` framing)
- Add `LOG_LEVEL` to `.env.template`

## Architecture

### New file: `briefcast/logging_config.py`

Single `setup_logging(level: str = "INFO") -> None` function. Called once at the top of `main()` in `cli.py`, after `load_dotenv()`. Configures:

- `RichHandler` on the root `briefcast` logger
- Format: `[HH:MM:SS] LEVEL message`
- Logger name shown at DEBUG level for tool context
- `LOG_LEVEL` env var read here; invalid values fall back to `INFO` with a warning

### Logger per module

Every module gets:

```python
import logging
logger = logging.getLogger(__name__)
```

Logger names (`briefcast.tools.elevenlabs`, etc.) replace manual `[TTS]`, `[DL]`, `[Transcribe]` prefixes.

### Dependency

`rich` added to `pyproject.toml` as a runtime dependency.

## Log Level Mapping

| Message | Module | Level |
|---------|--------|-------|
| `Downloading: url` | cli | INFO |
| `Trimming audio to Ns` | cli | INFO |
| `Saved to: path` | cli | INFO |
| `Transcribing...` | cli | INFO |
| `Done — language: X, words: N` | cli | INFO |
| `Extracting highlights...` | cli | INFO |
| `Checking quota (N chars)...` | cli | INFO |
| `Synthesising N chapter(s)...` | cli | INFO |
| `Assembling audio...` | cli | INFO |
| `Done: path` | cli | INFO |
| All pipeline error messages | cli | ERROR |
| `cache hit: file` | elevenlabs | DEBUG |
| `synthesising N chars — "title"` | elevenlabs | DEBUG |
| `done` | elevenlabs | DEBUG |
| `retrying in Ns (attempt N)` | youtube / elevenlabs | WARNING |

`retry_call`'s `on_retry` callback stays as-is — callers pass `lambda attempt, wait, exc: logger.warning(...)`.

## Progress Bars

Single `rich.progress.Progress` instance created in `cli.py` and active for the whole pipeline run. Rich integrates the Progress display with `RichHandler` so log lines don't break bars.

### Download — determinate bar

yt-dlp calls `_progress_hook` inside `youtube.py` with `%`, speed, and ETA. `download_audio()` gains an optional `on_progress: Callable[[float, str, str], None]` param (pct, speed, eta_str). `cli.py` creates a Rich task and passes an updater as the callback.

### Transcription — indeterminate spinner

No duration known. `cli.py` starts a spinner task before calling `transcribe()` and stops it after.

### TTS synthesis — determinate bar

`cli.py` knows chapter count before calling `synthesise_chapters()`. `synthesise_chapters()` gains an optional `on_chapter_done: Callable[[int], None]` param. `cli.py` advances the bar on each callback.

### ffmpeg assembly

Fast (~seconds). No bar — INFO log sufficient.

## `.env` Control

```
# .env / .env.template
LOG_LEVEL="INFO"  # optional — DEBUG | INFO | WARNING | ERROR
                  # DEBUG: tool internals, cache hits, retry detail
                  # INFO: pipeline progress (default)
                  # WARNING: problems only, silent on success
                  # ERROR: fatal errors only
```

- Default when unset: `INFO`
- Invalid values fall back to `INFO` with a logged warning
- Rich's own env vars (`NO_COLOR`, `TERM`) honoured automatically

## `--trim` Documentation

`--trim N` is a first-class CLI flag, not a dev shortcut. Updates:

- `argparse` help: remove "(for development)" qualifier
- README: document `--trim` alongside other flags
- Log message: `Trimming audio to Ns` at INFO (was `[DEV] Trimming to Ns`)

## README Updates

- `LOG_LEVEL` env var: explain available levels and what each shows
- Note on progress bars: what users see at INFO vs DEBUG
- `--trim` flag: document as first-class usage flag alongside `--lang`

## Out of Scope

- File logging
- Structured / JSON log output
- Log rotation
- Per-module log level overrides
