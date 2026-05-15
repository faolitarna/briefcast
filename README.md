# Briefcast

Audio highlight reel generator from YouTube podcasts. Takes a YouTube URL and produces a short, structured audio clip containing only the key insights — optionally translated into a different language.

## Architecture

```
YouTube URL + --lang
       │
       ▼
  yt-dlp               download audio (.webm)
       │
       ▼
  ElevenLabs           transcribe → transcript JSON
  Scribe v2            (language auto-detected)
       │
       ▼
  LLM via LiteLLM      evidence-first extraction →
  (OpenAI / any)       up to 5 titled chapters
       │               (translated inline if --lang differs)
       ▼
  ElevenLabs TTS       synthesise per chapter → .mp3 files
       │
       ▼
  ffmpeg               concat + loudnorm → output.m4a
```

## How It Works

1. Downloads audio from YouTube via yt-dlp
2. Transcribes using ElevenLabs Scribe v2
3. Extracts highlights using an LLM (evidence-first, grounded in transcript)
4. Synthesises speech using ElevenLabs TTS
5. Assembles final audio with ffmpeg

## Tech Stack

| Component | Technology |
|-----------|-----------|
| Audio download | [yt-dlp](https://github.com/yt-dlp/yt-dlp) |
| Transcription | ElevenLabs Scribe v2 |
| Highlight extraction | LLM via [LiteLLM](https://github.com/BerriAI/litellm) (default: `openai/gpt-5.4-mini`) |
| TTS synthesis | ElevenLabs TTS |
| Audio assembly | ffmpeg |
| Orchestration | Plain Python (no framework) |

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

### Install

```bash
uv sync
```

`uv sync` does three things:
1. Creates a virtual environment in `.venv/`
2. Installs runtime dependencies (yt-dlp, ElevenLabs SDK, LiteLLM, etc.)
3. Installs the `briefcast` package itself — this is what makes `uv run briefcast` work

After this, `uv run <anything>` automatically uses `.venv/` without you having to activate it.

**If you only want to run briefcast** (no tests, no dev tools):

```bash
uv sync --no-dev
```

**If you want to develop** (run tests, etc.) — the default `uv sync` already includes dev dependencies like `pytest`.

> **Re-run `uv sync` after:** cloning the repo, pulling changes to `pyproject.toml`, or switching Python versions.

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
| `LOG_LEVEL` | No | Logging verbosity: `DEBUG`, `INFO` (default), `WARNING`, `ERROR` |

## Usage

```bash
uv run briefcast <youtube-url> [--lang EN|PL|DE] [--trim SECONDS]
```

### Language Support

- **Input**: English, Polish, German — auto-detected from audio
- **Output**: `--lang EN` (default: matches input), `--lang PL`, `--lang DE`
- Cross-language works: English podcast → Polish highlights

### Examples

```bash
# English podcast, English output (default)
uv run briefcast "https://www.youtube.com/watch?v=abc123"

# English podcast, Polish output
uv run briefcast "https://www.youtube.com/watch?v=abc123" --lang PL

# Trim input to 2 minutes
uv run briefcast "https://www.youtube.com/watch?v=abc123" --trim 120

# Show verbose debug output (cache hits, retry detail)
LOG_LEVEL=DEBUG uv run briefcast "https://www.youtube.com/watch?v=abc123"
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
# Run all tests
uv run pytest

# Run single test file
uv run pytest tests/test_highlight_extractor.py -x
```
