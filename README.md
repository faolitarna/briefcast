# Briefcast

Generates short audio highlight reels from YouTube podcasts. Given a URL, produces a structured `.m4a` clip of actionable insights — optionally translated to a different language than the source.

## How It Works

1. **Download** — fetches audio from YouTube via yt-dlp
2. **Transcribe** — converts audio to text using Whisper large-v3-turbo via OpenRouter (language auto-detected)
3. **Extract** — LLM identifies actionable insights grounded in transcript quotes, structures them as an overview, up to 5 titled chapters, and a closing. Translates inline if output language differs from source
4. **Synthesise** — ElevenLabs TTS renders each section to speech
5. **Assemble** — ffmpeg concatenates sections with silence gaps, normalises loudness, encodes to AAC

## Architecture

```mermaid
flowchart TD
    IN(["YouTube URL + --lang"])

    DL["yt-dlp\ndownload audio"]
    TR["Whisper via OpenRouter\ntranscribe"]
    EX["LLM via OpenRouter\nextract highlights"]
    TTS["ElevenLabs TTS\nsynthesise speech"]
    ASM["ffmpeg\nassemble .m4a"]

    OUT(["output.m4a"])

    IN --> DL
    DL -->|.webm| TR
    TR -->|transcript JSON| EX
    EX -->|chapter scripts| TTS
    TTS -->|.mp3 per section| ASM
    ASM --> OUT
```

| Component | Technology |
|-----------|-----------|
| Audio download | [yt-dlp](https://github.com/yt-dlp/yt-dlp) |
| Transcription | Whisper via [OpenRouter](https://openrouter.ai) (`openai/whisper-large-v3-turbo`) |
| Highlight extraction | LLM via [OpenRouter](https://openrouter.ai) (default: `anthropic/claude-sonnet-5.6`) |
| TTS synthesis | ElevenLabs TTS |
| Audio assembly | ffmpeg |
| Orchestration | Plain Python (no framework) |

## Setup

### Prerequisites

- Python 3.13+
- [uv](https://docs.astral.sh/uv/)
- [ffmpeg](https://ffmpeg.org/download.html)

### Environment Variables

Copy `.env.template` to `.env` and fill in your keys:

```bash
cp .env.template .env
```

| Variable | Required | Description |
|----------|----------|-------------|
| `ELEVENLABS_API_KEY` | Yes | API key for TTS synthesis. |
| `OPENROUTER_API_KEY` | Yes | OpenRouter API key for transcription and highlight extraction. |
| `LLM_MODEL` | No | OpenRouter model ID for highlight extraction. Default: `anthropic/claude-sonnet-5.6`. The model must support reasoning and structured outputs. |
| `ELEVENLABS_VOICE_EN` | No | Voice ID for English output. Built-in fallback exists. |
| `ELEVENLABS_VOICE_PL` | Yes (for `--lang PL`) | Voice ID for Polish output. No fallback. |
| `ELEVENLABS_VOICE_DE` | Yes (for `--lang DE`) | Voice ID for German output. No fallback. |
| `ELEVENLABS_COST_PER_1K_CHARS` | No | USD per 1,000 TTS characters for cost estimates in logs. Default: `0.30`. |
| `LOG_LEVEL` | No | Log verbosity: `DEBUG`, `INFO` (default), `WARNING`, `ERROR`. |

### Install and Run

```bash
uv sync --no-dev
uv run briefcast <youtube-url> [--lang EN|PL|DE] [--trim SECONDS]
```

`uv sync` creates a virtualenv in `.venv/`, installs dependencies, and registers the `briefcast` CLI entry point. `uv run` uses `.venv/` automatically — no manual activation needed.

Re-run `uv sync` after cloning, after `pyproject.toml` changes, or after switching Python versions.

### Language Support

- **Input**: English, Polish, German — auto-detected from audio
- **Output**: `--lang EN` (default: matches input), `--lang PL`, `--lang DE`
- Cross-language supported: e.g. English podcast → Polish highlights

### Examples

```bash
# English podcast → English highlights (default)
uv run briefcast "https://www.youtube.com/watch?v=abc123"

# English podcast → Polish highlights
uv run briefcast "https://www.youtube.com/watch?v=abc123" --lang PL

# Trim input audio to first 2 minutes (useful for testing)
uv run briefcast "https://www.youtube.com/watch?v=abc123" --trim 120

# Verbose logging — shows cache hits, retry waits, per-chapter TTS detail
LOG_LEVEL=DEBUG uv run briefcast "https://www.youtube.com/watch?v=abc123"
```

## Output Format

- Container: `.m4a` (MPEG-4 audio)
- Codec: AAC-LC, 128 kbps, 44.1 kHz
- Loudness: normalised to −16 LUFS
- Structure: overview → up to 5 titled chapters → closing, 1.5s silence between sections

## Troubleshooting

| Error | Cause | Fix |
|-------|-------|-----|
| `Invalid URL` | Non-YouTube URL | Provide a `youtube.com` or `youtu.be` URL |
| `Download failed` | yt-dlp network error | Check connection; retries automatically |
| `Quota exceeded` | ElevenLabs free tier exhausted | Wait for reset or upgrade plan |
| `Transcription failed` or `Extraction failed`, with `OpenRouter answered 401` | Wrong OpenRouter key | Check `OPENROUTER_API_KEY` |
| `Transcription failed` or `Extraction failed`, with `OpenRouter answered 402` | No OpenRouter credits left | Add credits at openrouter.ai |
| `Transcription timed out` | The podcast may be too long: the limit is roughly 75 minutes, estimated from one test | Use a shorter podcast, or `--trim` |
| `TTS failed` | ElevenLabs transient error | Retries automatically; check API status if persistent |
| `Assembly failed` | ffmpeg encoding error | Verify ffmpeg is installed and up to date |
| `Unsupported input language` | Podcast not in EN/PL/DE | Only English, Polish, German supported |

## Development

### Dev Install

```bash
uv sync
uv run prek install
```

Includes dev dependencies (`pytest`, linters). Omit `--no-dev` to get them.

Run `uv run prek install` once in each new clone. The checks then run before each commit, and `uv audit` runs before each push.

### Tests and Linting

```bash
./run-code-checks                                  # all checks: format, lint, complexity, types, tests
uv run pytest                                      # all tests
uv run pytest tests/test_highlight_extractor.py -x  # single file, stop on first failure
uv run ruff check briefcast/ tests/                 # lint
uv run ruff format briefcast/ tests/                # format
uv run ty check                                     # type check
```

### Agent Skills

Agentic coding skills (ElevenLabs, etc.) tracked in `skills-lock.json` but not committed. Reinstall after cloning:

```bash
npx skills add elevenlabs/skills
```
