# Briefcast

Audio highlight reel generator from YouTube podcasts. See `specs/briefcast-project-spec.md` for full requirements.

## Tech stack

Python 3.13+, ElevenLabs (TTS), OpenRouter SDK (transcription + LLM), yt-dlp, ffmpeg

## Development

- Package manager: uv
- Test runner: `pytest`
- Run single test: `pytest tests/test_<name>.py -x`
- Run all tests: `pytest`

## Project structure

```
briefcast/          # Application package (entry point: cli.py, run via __main__.py)
tests/              # pytest tests — mock all external APIs
specs/              # Project specifications
output/             # Generated audio files (gitignored)
```

## Project rules

### Tier split
- Tier 0 — deterministic code (parsing, validation, data models)
- Tier 1 — deterministic + tool calls (external I/O: yt-dlp, Whisper via OpenRouter, ElevenLabs, ffmpeg)
- Tier 2 — LLM reasoning (highlight extraction, translation via OpenRouter)

### Layer boundaries
- `briefcast/cli.py` — CLI entry point and pipeline orchestration
- `briefcast/tools/` — all external I/O (one file per service)
- `briefcast/models.py` — dataclasses / structured data
- No LLM calls outside `briefcast/tools/llm.py`
- No transcription calls outside `briefcast/tools/transcription.py`
- `briefcast/tools/openrouter.py` holds the shared OpenRouter client and its error handling
- No ElevenLabs calls outside `briefcast/tools/elevenlabs.py`
- No ffmpeg calls outside `briefcast/tools/ffmpeg.py`
- Node functions accept state, return dict updates — keep them thin

### Caching
All intermediate outputs (transcript JSON, chapter scripts, per-chapter MP3s) cache to `./tmp/`. Reuse on re-run. Never skip cache in production paths.

### Error handling
Follow the Failure Taxonomy in `specs/briefcast-project-spec.md`. Retryable errors use exponential backoff (max 4 attempts). Non-retryable errors halt immediately — no silent skips. All API-calling code must support this retry strategy.

### Secrets
Never commit .env or API keys.
