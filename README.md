# Briefcast

Makes any podcast brief.

## Setup

### Prerequisites

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- [ffmpeg](https://ffmpeg.org/download.html)

### Install dependencies

```bash
uv sync
```

### API keys

You'll need accounts and API keys for:

- [ElevenLabs](https://elevenlabs.io) — transcription and TTS
- [Anthropic](https://console.anthropic.com) — LLM (highlight extraction and translation)

Copy `.env.example` to `.env` and fill in your keys:

```bash
cp .env.example .env
```

### Claude Code skills

This project uses [Claude Code](https://docs.anthropic.com/en/docs/claude-code) with several skills from the [ElevenLabs skills registry](https://github.com/elevenlabs/skills). Install them with:

```bash
npx skills add elevenlabs/skills
```

The `skills-lock.json` in the repo pins exact versions — the installer will verify integrity.

## Usage

```bash
uv run python main.py <youtube-url> [--lang EN|PL|DE]
```
