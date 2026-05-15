# Briefcast

Audio highlight reel generator from YouTube podcasts. Takes a YouTube URL and produces a short, structured audio clip containing only the key insights — optionally translated into a different language.

## Architecture

```mermaid
flowchart TD
    IN(["YouTube URL + --lang"])

    DL["yt-dlp\nDownload audio"]
    TR["ElevenLabs Scribe v2\nTranscribe → JSON\nlanguage auto-detected"]
    EX["LLM via LiteLLM\nEvidence-first extraction\noverview + up to 5 chapters + closing\ntranslated inline if --lang differs"]
    TTS["ElevenLabs TTS\nSynthesise overview, chapters, closing → .mp3"]
    ASM["ffmpeg\nConcat + loudnorm"]

    OUT(["output.m4a"])

    IN --> DL
    DL -->|".webm audio"| TR
    TR -->|"transcript JSON"| EX
    EX -->|"chapter scripts"| TTS
    TTS -->|".mp3 files"| ASM
    ASM --> OUT
```

## How It Works

1. Downloads audio from YouTube via yt-dlp
2. Transcribes using ElevenLabs Scribe v2
3. Extracts an overview, up to 5 highlight chapters, and a closing using an LLM (evidence-first, grounded in transcript)
4. Synthesises each section to speech using ElevenLabs TTS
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
- Structure: overview → up to 5 titled chapters → closing, with 1.5s silence between each section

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
| `ELEVENLABS_API_KEY` | Yes | ElevenLabs API key used for both Scribe v2 transcription and TTS synthesis. Get yours at elevenlabs.io/app/speech-synthesis. |
| `OPENAI_API_KEY` | Yes | OpenAI API key. LiteLLM reads this automatically when `LLM_MODEL` is an `openai/` model. |
| `LLM_MODEL` | No | LiteLLM model string for highlight extraction (default: `openai/gpt-5.4-mini`). Any LiteLLM-supported model works, e.g. `anthropic/claude-haiku-4-5`. |
| `ELEVENLABS_VOICE_EN` | No | ElevenLabs voice ID for English output. Has a built-in fallback so this is optional — override to use your preferred voice. Find voice IDs at elevenlabs.io/app/voice-library. |
| `ELEVENLABS_VOICE_PL` | Yes (for PL) | ElevenLabs voice ID for Polish output. Required when `--lang PL` is used; no built-in fallback for Polish. |
| `ELEVENLABS_VOICE_DE` | Yes (for DE) | ElevenLabs voice ID for German output. Required when `--lang DE` is used; no built-in fallback for German. |
| `ELEVENLABS_COST_PER_CREDIT` | No | USD per 1,000 ElevenLabs TTS credits, used only for cost estimates printed in the log. Does not affect API behaviour. Default is `0.30` (Free/Creator PAYG rate). Common rates: Creator=0.30, Pro=0.24, Scale=0.18, Business=0.12. Check your exact rate at elevenlabs.io/app/billing under "Usage based billing". |
| `ELEVENLABS_SCRIBE_COST_PER_HOUR` | No | USD per hour of audio transcribed via Scribe v2, used only for cost estimates in the log. Default is `0.22`. Check current rate at elevenlabs.io/pricing/api. |
| `LOG_LEVEL` | No | Controls log verbosity. `DEBUG` shows cache hits, retry waits, and per-chapter TTS details. `INFO` (default) shows pipeline progress. `WARNING` is silent on success. `ERROR` shows fatal errors only. |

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

### Claude Code Skills

Agent skills (ElevenLabs, etc.) are tracked in `skills-lock.json` but not committed. Reinstall from the lock file after cloning:

```bash
npx skills add elevenlabs/skills
```
