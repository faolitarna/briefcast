# Briefcast

Turns long podcasts into short audio summaries. The input is an audio file or a YouTube URL. See `specs/briefcast-project-spec.md` for full requirements and `docs/setup-and-usage.md` for setup, options and errors.

## Tech stack

Python 3.14+, OpenRouter SDK (transcription + LLM + TTS), yt-dlp, ffmpeg

## Development

- Package manager: uv
- Test runner: `pytest`
- Run single test: `pytest tests/test_<name>.py -x`
- Run all tests: `pytest`

## Project structure

```
briefcast/          # Application package (entry point: cli.py, run via __main__.py)
code_checks/        # Generic checks behind `./run-code-checks`; keep Briefcast names out
tests/              # pytest tests — mock all external APIs
specs/              # Project specifications
tmp/                # Saved results and generated audio files (gitignored)
```

## Project rules

### Tier split
- Tier 0 — deterministic code (parsing, validation, data models)
- Tier 1 — deterministic + tool calls (external I/O: yt-dlp, Whisper and MAI-Voice via OpenRouter, ffmpeg)
- Tier 2 — LLM reasoning (highlight extraction, translation via OpenRouter)

### Layer boundaries
- `briefcast/cli.py` — CLI entry point and pipeline orchestration
- `briefcast/run_report.py` — everything that a run prints, except logs
- `briefcast/config.py` — all settings and the results folder; no other file reads environment variables
- `briefcast/tools/` — all external I/O (one file per service)
- `briefcast/models.py` — dataclasses / structured data
- `briefcast/models.py` must not import `briefcast/tools/`. Import Linter checks this.
- No LLM calls outside `briefcast/tools/llm.py`
- No transcription calls outside `briefcast/tools/transcription.py`
- `briefcast/tools/openrouter.py` holds the shared OpenRouter client and its error handling
- No text-to-speech calls outside `briefcast/tools/tts.py`
- No ffmpeg calls outside `briefcast/tools/ffmpeg.py`

### Caching
All intermediate outputs (transcript JSON, chapter scripts, per-chapter MP3s) cache to `tmp/` in the root of the repository. Reuse on re-run. Never skip cache in production paths.

### Error handling
Follow the Failure Taxonomy in `specs/briefcast-project-spec.md`. Retryable errors use exponential backoff (max 4 attempts). Non-retryable errors halt immediately — no silent skips. All API-calling code must support this retry strategy.

### Secrets
Never commit .env or API keys.
