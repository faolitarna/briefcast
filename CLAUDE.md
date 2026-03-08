# Briefcast

Audio highlight reel generator from YouTube podcasts. See @specs/briefcast-project-spec.md for full requirements.

## Tech stack

Python 3.12+, LangGraph (orchestrator), ElevenLabs (transcription + TTS), Anthropic API (LLM), yt-dlp, ffmpeg

## Development

- Package manager: uv
- Test runner: `pytest`
- Run single test: `pytest tests/test_<name>.py -x`
- Run all tests: `pytest`

## Project structure

```
briefcast/          # Application package
tests/              # pytest tests — mock all external APIs
specs/              # Project specifications
output/             # Generated audio files (gitignored)
```

## Conventions

- External API calls live in `briefcast/tools/`, never in node functions directly
- Node functions accept state, return dict updates — keep them thin
- All API-calling code must support the retry strategy from the spec
- Never commit .env or API keys
