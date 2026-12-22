# Project Spec: Briefcast

## Problem Statement
Long-form podcasts (45+ min) are time-inefficient to consume in full. Briefcast takes a public YouTube URL and produces a short, structured audio highlight reel containing only actionable insights — optionally translated into a different language than the source. Designed for anyone who wants to extract practical value from podcasts without listening to the full episode.

## Goals
- Accept a YouTube URL and produce a compressed audio highlights clip (max 10 min)
- Extract actionable insights using an LLM — focused on practical takeaways a listener can act on immediately
- Structure highlights as titled mini-chapters (max 5) to aid retention
- Support input in English, Polish, and German
- Support output in English, Polish, and German independently of input language
- Stay within ElevenLabs free tier limits; minimise LLM API costs

## Non-Goals
- No web UI
- No user accounts or authentication
- No real-time or streaming processing
- No support for non-YouTube URLs (v1)
- No mobile app
- No speaker emotion detection or ElevenLabs audio intelligence features (deferred to v2)

## System Overview
```
YouTube URL + output language
  → yt-dlp (audio download)
  → Whisper via OpenRouter (transcription)
  → LLM via OpenRouter (evidence-first highlight extraction + chapter structuring)
  → Translation node (skipped if input language = output language)
  → ElevenLabs TTS (voice synthesis per chapter)
  → ffmpeg (audio assembly)
  → AAC output (.m4a)
```

## Components
| Component | Responsibility | Technology |
|-----------|---------------|------------|
| Downloader | Fetch audio from YouTube URL | yt-dlp |
| Transcriber | Convert audio to transcript | Whisper large-v3-turbo via OpenRouter |
| Highlight Extractor | Extract supporting quotes, then synthesise actionable insights as titled chapters | LLM via OpenRouter |
| Translator | Translate chapter text to target language if needed | LLM via OpenRouter |
| TTS Synthesiser | Convert chapter text to spoken audio | ElevenLabs TTS |
| Audio Assembler | Concatenate chapter audio into single .m4a file | ffmpeg |
| Orchestrator | Manage pipeline state and step transitions | Plain Python |

## Key Interfaces
- **Input:** YouTube URL (string) + target output language (EN / PL / DE)
- **Output:** Single .m4a audio file, max 10 minutes, structured as titled mini-chapters

## Output Contract
- Maximum 5 chapters, maximum 10 minutes total audio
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
- ElevenLabs free tier character quota applies to TTS
- LLM API costs minimised — smaller models preferred where quality allows. Model configurable via LLM_MODEL env var (OpenRouter model ID). Default: anthropic/claude-sonnet-5.6 with medium reasoning effort
- Input podcasts assumed to be publicly accessible via yt-dlp
- Input audio quality assumed sufficient for Whisper transcription
- Combined chapter scripts from the extractor must not exceed 1,500 words total (enforced in prompt and validated programmatically)
- TTS requests must be sent per-chapter, with each request under 2,500 characters, to stay within ElevenLabs per-request limits
- All intermediate outputs (transcript JSON, chapter scripts, per-chapter MP3s) are cached to `./tmp/` — reused on re-run to avoid redundant API calls during development. `./tmp/` is gitignored
- Retry and halt behaviour defined in Failure Taxonomy below

## Extraction Criteria
An insight qualifies as actionable if a listener could do something concretely different after hearing it. Chapter titles should be short and descriptive enough to aid recall without listening to the audio. If zero actionable insights are found, the extractor must return `no_highlights` with a reason string instead of fabricating content.

### Calibration Examples

**Actionable (include):**
- "Use the 5-minute rule to beat procrastination by committing to just 5 minutes of a task."
- "Block 90-minute deep work sessions in your calendar and treat them as non-negotiable meetings with yourself."
- "Before every meal, drink a full glass of water — it reduces overeating and improves digestion within days."

**Not actionable (exclude):**
- "Procrastination is a major barrier to productivity."
- "Successful people tend to have strong morning routines."
- "Gut health plays an important role in overall well-being."

### Evidence-First Extraction
The LLM must ground all highlights in actual transcript content. The extraction prompt must first identify supporting quotes from the transcript, then synthesise chapters from those quotes only. The extractor must not introduce advice or claims that the speaker did not make.

## Failure Taxonomy

| Error | Retryable | Example |
|-------|-----------|---------|
| `InvalidURL` | No | Malformed or non-YouTube URL |
| `DownloadFailed` | Yes | yt-dlp network timeout |
| `QuotaExceeded` | No | ElevenLabs free tier exhausted |
| `CompressFailed` | No | ffmpeg cannot read the downloaded audio |
| `TranscriptionFailed` | Yes | OpenRouter 500 / rate limit during transcription |
| `TranscriptionTimedOut` | No | Podcast too long for one request; each attempt might be billed |
| `LLMFailed` | Yes | LLM API 500 / rate limit, or an answer that fails the checks |
| `RequestRejected` | No | OpenRouter 401 (wrong key) or 402 (no credits) |
| `TTSFailed` | Yes | ElevenLabs TTS transient error |
| `AssembleFailed` | No | ffmpeg encoding error (likely a code bug) |

- **Retryable errors** follow the exponential backoff strategy (max 4 attempts, max 2 minutes total wait).
- **Non-retryable errors** halt the pipeline immediately with a clear error message — no retries, no silent skips.
- `QuotaExceeded` should be detected proactively where possible (check remaining quota before making a call).

## Phases

### Phase 1: Foundation [DONE]
Project setup, spec, YouTube audio download, ElevenLabs Scribe v2 transcription.
- **Demo:** URL → downloaded audio → transcript JSON

### Phase 2: Highlight Extraction [DONE]
LiteLLM integration, evidence-first extraction prompt, actionable insight filtering.
- Built `briefcast/tools/llm.py` — LiteLLM wrapper with retry
- Built `briefcast/tools/extractor.py` — evidence-first extraction, word count validation, `NoHighlightsFound`
- **Demo:** URL → printed chapters with supporting quotes

**Substeps** (see `specs/steps/`):
- [2a: LLM Infrastructure](steps/step-2a.md) — `call_llm()` wrapper with retry; `LLMFailed` + `NoHighlightsFound` errors
- [2b: Highlight Extractor](steps/step-2b.md) — `Chapter` dataclass; single-call extraction with reasoning; validation; caching
- [2c: Demo Wiring](steps/step-2c.md) — extend `main.py`; print chapters to stdout

### Phase 3: Audio Pipeline [DONE]
TTS synthesis, ffmpeg assembly, end-to-end orchestration (EN only).
- `synthesise_chapters()` added to `briefcast/tools/elevenlabs.py` — per-chapter TTS, caching, 2,500-char guard
- Built `briefcast/tools/ffmpeg.py` — `concat_to_m4a()` with silence gaps, loudnorm, AAC-LC encoding
- Wired pipeline in `main.py`: download → transcribe → extract → TTS → assemble → .m4a
- **Note:** TTS lives in `elevenlabs.py` (one file per service), not a separate `tts.py`
- **Demo:** URL → playable .m4a highlight reel (EN only) ✅ verified

### Phase 4: Translation [DONE]
Conditional translation node, multi-language TTS voice selection.
- `--lang EN|PL|DE` flag; defaults to detected input language
- Translation handled via `output_language` param in extraction prompt — no separate translator node needed
- Per-language voice selection via `ELEVENLABS_VOICE_EN/PL/DE` env vars
- ISO 639-2 normalisation for ElevenLabs Scribe codes (`pol`→`PL`, etc.)
- Input language validation — unsupported languages halt before LLM/TTS
- Per-lang cache isolation (`ch_{i}_{lang}.mp3`, `output_{lang}.m4a`)
- Title pause via SSML `<break time="1.5s"/>` — one TTS call per chapter
- **Demo:** URL → .m4a in PL or DE from English source ✅

### Phase 5: Hardening [DONE]
Retry strategy, error taxonomy, quota checks, caching audit, cleanup.
- Shared `retry_call()` utility in `briefcast/retry.py` — replaces 3 duplicate retry loops
- `InvalidURL` + `DownloadFailed` errors added; download now has retry
- Proactive `check_quota()` before TTS — estimates chars needed, raises `QuotaExceeded` if insufficient
- `--trim N` CLI flag replaces hardcoded `DEV_TRIM` constant
- README updated with full setup, usage, troubleshooting docs
- Caching audited — no changes needed (already correct)
- **Demo:** Pipeline handles transient failures gracefully ✅

### Phase 6: Long Transcript Support
Handle 2h+ podcasts where full transcript may degrade LLM extraction quality.
- Current approach sends entire transcript in one LLM call (~24k tokens for 2h)
- Likely approach: map-reduce chunking — split transcript into segments, extract per chunk, merge/deduplicate
- Alternative: test single-call quality first, only add chunking if needed
- Token estimation and cost-awareness before LLM calls
- Transcription sends the whole audio in one request. The provider stops after 60 seconds, which is roughly 75 minutes of audio (estimated from one test), so longer podcasts need the audio split
- **Prerequisite:** Remove DEV_TRIM and verify baseline quality on full-length podcast
- **Demo:** 2h podcast → quality highlights without context window or quality issues

### Phase 7: UX improvements & polishing 
- Use typer and some boxes for nice terminal UI 
- Turn into full package/library 

## Boundaries
✅ Always: Process one URL at a time. Check API quotas before making calls. Run tests before committing.  
⚠️ Ask first: Switching to a paid API tier. Adding input sources beyond YouTube. Adding new output languages.  
🚫 Never: Store or transmit sensitive user data. Commit API keys or .env files.

## Open Questions
- ~~Which LLM model will be used for extraction and translation?~~ Resolved: configurable via LLM_MODEL env var, default anthropic/claude-sonnet-5.6 with medium reasoning
- ~~Which ElevenLabs voices will be used for each output language (EN / PL / DE)?~~ Resolved: configurable via `ELEVENLABS_VOICE_EN/PL/DE` env vars; EN has hardcoded fallback.

## Success Criteria
- [x] A 45-minute English podcast produces a highlight clip in under 10 minutes of processing time
- [x] Output contains 1–5 titled mini-chapters totalling ≤ 10 minutes *(chapters ≤5 and scripts ≤1,500 words enforced; audio duration not capped programmatically)*
- [ ] All highlights are actionable by the extraction criterion above — no generic summaries *(evidence-first prompt implemented; quality depends on LLM output, not verified at scale)*
- [x] Translation node is skipped when input and output language match *(output_language defaults to detected input lang; extraction prompt handles translation inline)*
- [x] Output audio is correctly synthesised in Polish when Polish is selected
- [x] Output audio is correctly synthesised in German when German is selected
- [x] Retryable errors use exponential backoff; non-retryable errors halt immediately *(LLM, TTS, Transcription, Download all use `retry_call` with [5s,15s,30s] waits; non-retryable errors halt immediately)*
- [x] Extractor grounds highlights in transcript quotes (evidence-first prompting)
- [x] Extractor returns `no_highlights` when zero actionable insights are found
- [x] Combined chapter scripts do not exceed 1,500 words
- [x] Each TTS request stays under 2,500 characters
- [x] Intermediate outputs are cached to `./tmp/` and reused on re-run
- [x] Chapter titles are spoken aloud before each chapter's content
- [x] 1.5 seconds of silence between chapters
- [x] Output .m4a meets format spec (AAC-LC, 128 kbps, -16 LUFS) and plays on iPhone
- [x] Pipeline runs fully locally with no manual steps between URL input and audio output
