# Project Spec: Briefcast

## Problem Statement
Long-form podcasts (45+ min) are time-inefficient to consume in full. Briefcast takes an audio file or a public YouTube URL and produces a short, structured audio summary of the most important ideas — optionally translated into a different language than the source. Designed for anyone who wants to get the main ideas of podcasts without listening to the full episode.

## Goals
- Accept an audio file or a YouTube URL and produce a short audio summary (target: at most 10 min)
- Extract the most important ideas using an LLM, and keep explicit advice and warnings
- Structure highlights as titled mini-chapters (max 5) to aid retention
- Support input in English, Polish, and German
- Support output in English, Polish, and German independently of input language
- Minimise API costs

## Non-Goals
- No web UI
- No user accounts or authentication
- No real-time or streaming processing
- No support for other URLs
- No mobile app
- No speaker emotion detection or audio intelligence features (deferred to v2)

## System Overview
```
audio file or YouTube URL + output language
  → copy of the file, or yt-dlp (audio download)
  → Whisper via OpenRouter (transcription)
  → LLM via OpenRouter (evidence-first highlight extraction, chapter structuring and translation)
  → MAI-Voice-2.1-Flash via OpenRouter (voice synthesis per section)
  → ffmpeg (audio assembly)
  → AAC output (.m4a)
```

## Components
| Component | Responsibility | Technology |
|-----------|---------------|------------|
| File import | Copy a local audio file into the work folder | Plain Python |
| Downloader | Fetch audio from YouTube URL | yt-dlp |
| Transcriber | Convert audio to transcript | Whisper large-v3-turbo via OpenRouter |
| Highlight Extractor | Extract supporting quotes, then write the most important ideas as titled chapters in the output language | LLM via OpenRouter |
| TTS Synthesiser | Convert chapter text to spoken audio | MAI-Voice-2.1-Flash via OpenRouter |
| Audio Assembler | Concatenate chapter audio into single .m4a file | ffmpeg |
| Orchestrator | Manage pipeline state and step transitions | Plain Python |

## Key Interfaces
- **Input:** audio file path or YouTube URL (string) + target output language (EN / PL / DE)
- **Output:** Single .m4a audio file, structured as titled mini-chapters

## Output Contract
- Maximum 5 chapters
- Target of 10% of the podcast, at most about 5 minutes. The code does not enforce it
- Chapter titles are spoken aloud as an intro line before each chapter's content
- 1.5 seconds of silence inserted between chapters
- Audio format (iPhone-native playback):
  - Container: `.m4a` (MPEG-4 audio)
  - Codec: AAC-LC
  - Bitrate: 128 kbps
  - Sample rate: 44.1 kHz
  - Loudness: normalized to -16 LUFS via ffmpeg `loudnorm` filter

## Constraints & Assumptions
- Local setup only — no deployment
- LLM API costs minimised — smaller models preferred where quality allows. Model configurable via LLM_MODEL env var (OpenRouter model ID). Default: anthropic/claude-haiku-5.5 with high reasoning effort
- YouTube podcasts assumed to be publicly accessible via yt-dlp
- Input audio quality assumed sufficient for Whisper transcription
- Combined chapter scripts from the extractor must not exceed 1,500 words total. The prompt sets the limit from the podcast duration, at most 754 words, and the code rejects more than 1,500
- All intermediate outputs (transcript JSON, chapter scripts, per-chapter MP3s) are cached to `tmp/` in the root of the repository — reused on re-run to avoid redundant API calls during development. `tmp/` is gitignored
- Retry and halt behaviour defined in Failure Taxonomy below

## Extraction Criteria
An idea qualifies as a highlight if the speaker develops or stresses it, or if it is a clear conclusion, warning or recommendation. A chapter does not need to contain advice, and the extractor must not turn a comment into advice. Chapter titles should be short and descriptive enough to aid recall without listening to the audio. If no highlight is found, the extractor raises `NoHighlightsFound` instead of fabricating content.

### Evidence-First Extraction
The LLM must ground all highlights in actual transcript content. The extraction prompt must first identify supporting quotes from the transcript, then synthesise chapters from those quotes only. The extractor must not introduce advice or claims that the speaker did not make.

## Failure Taxonomy

| Error | Retryable | Example |
|-------|-----------|---------|
| `SourceNotFound` | No | The audio file does not exist |
| `InvalidURL` | No | Malformed or non-YouTube URL |
| `DownloadFailed` | Yes | yt-dlp network timeout |
| `TrimFailed` | No | ffmpeg cannot trim the audio |
| `CompressFailed` | No | ffmpeg cannot read the audio |
| `TranscriptionFailed` | Yes | OpenRouter 500 / rate limit during transcription |
| `TranscriptionTimedOut` | No | Podcast too long for one request; each attempt might be billed |
| `UnsupportedLanguage` | No | The podcast is in Spanish |
| `LLMFailed` | Yes | LLM API 500 / rate limit, or an answer that fails the checks |
| `NoHighlightsFound` | No | The podcast has no clear main idea. The run ends without an error code |
| `RequestRejected` | No | OpenRouter 401 (wrong key) or 402 (no credits) |
| `TTSFailed` | Yes | OpenRouter 500 / rate limit / timeout during TTS |
| `AssembleFailed` | No | ffmpeg encoding error (likely a code bug) |

- **Retryable errors** follow the exponential backoff strategy (max 4 attempts, max 2 minutes total wait).
- **Non-retryable errors** halt the pipeline immediately with a clear error message — no retries, no silent skips.

## Boundaries
✅ Always: Process one podcast at a time. Run tests before committing.  
⚠️ Ask first: Switching to a paid API tier. Adding input sources beyond audio files and YouTube. Adding new output languages.  
🚫 Never: Store or transmit sensitive user data. Commit API keys or .env files.
