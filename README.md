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
- [OpenAI](https://platform.openai.com) — LLM via LiteLLM (highlight extraction and translation)

Copy `.env.template` to `.env` and fill in your keys:

```bash
cp .env.template .env
```

Required variables:

- `ELEVENLABS_API_KEY` — your ElevenLabs API key
- `OPENAI_API_KEY` — your OpenAI API key (LiteLLM reads this automatically)

Optional:

- `LLM_MODEL` — LiteLLM model string (default: `openai/gpt-5.4-mini`). See [LiteLLM docs](https://docs.litellm.ai/docs/providers) for supported providers.

## Usage

```bash
uv run python main.py <youtube-url> [--lang EN|PL|DE]
```
