# Project Spec: Briefcast

## Problem Statement
Long-form podcasts (45+ min) are time-inefficient to consume in full. Briefcast takes a public YouTube URL and produces a short, structured audio highlight reel containing only actionable insights — optionally translated into a different language than the source. Designed for anyone who wants to extract practical value from podcasts without listening to the full episode.

## Goals
- Accept a YouTube URL and produce a compressed audio highlights clip (max 10 min)
- Extract actionable insights using an LLM — focused on practical takeaways a listener can act on immediately
- Structure highlights as titled mini-chapters (max 5) to aid retention
- Support input in English, Polish, and German
- Support output in English, Polish, and German independently of input language
- Stay within ElevenLabs and Anthropic free tier limits where possible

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
  → ElevenLabs Scribe v2 (transcription)
  → Anthropic LLM (highlight extraction + chapter structuring)
  → Translation node (skipped if input language = output language)
  → ElevenLabs TTS (voice synthesis per chapter)
  → ffmpeg (audio assembly)
  → AAC output (.m4a)
```

## Components
| Component | Responsibility | Technology |
|-----------|---------------|------------|
| Downloader | Fetch audio from YouTube URL | yt-dlp |
| Transcriber | Convert audio to transcript | ElevenLabs Scribe v2 |
| Highlight Extractor | Select actionable insights, structure as titled chapters | Anthropic LLM |
| Translator | Translate chapter text to target language if needed | Anthropic LLM |
| TTS Synthesiser | Convert chapter text to spoken audio | ElevenLabs TTS |
| Audio Assembler | Concatenate chapter audio into single .m4a file | ffmpeg |
| Orchestrator | Manage pipeline state and step transitions | LangGraph |

## Key Interfaces
- **Input:** YouTube URL (string) + target output language (EN / PL / DE)
- **Output:** Single .m4a audio file, max 10 minutes, structured as titled mini-chapters

## Constraints & Assumptions
- Local setup only — no deployment
- ElevenLabs free tier character quota applies to both Scribe v2 and TTS
- Anthropic API costs minimised — smaller models preferred where quality allows
- Input podcasts assumed to be publicly accessible via yt-dlp
- Input audio quality assumed sufficient for Scribe v2 transcription
- Retry strategy: exponential backoff, max 4 attempts, up to 2 minutes total wait per API step
- On persistent failure: pipeline halts and surfaces error — no silent skips

## Extraction Criteria
An insight qualifies as actionable if a listener could do something concretely different after hearing it.

> Example: *"Go meditate for 5 minutes"* qualifies. *"Mindfulness is important"* does not.

The LLM highlight extractor must apply this criterion and produce between 1 and 5 titled chapters. Chapter titles should be short and descriptive enough to aid recall without listening to the audio.

## Boundaries
✅ Always: Process one URL at a time. Check API quotas before making calls. Run tests before committing.  
⚠️ Ask first: Switching to a paid API tier. Adding input sources beyond YouTube. Adding new output languages.  
🚫 Never: Store or cache user data. Commit API keys or .env files.

## Open Questions
- Which Anthropic model will be used for extraction and translation? (To be confirmed against free tier / cost constraints)
- Which ElevenLabs voices will be used for each output language (EN / PL / DE)? To be selected and tested before building the TTS node.

## Success Criteria
- [ ] A 45-minute English podcast produces a highlight clip in under 10 minutes of processing time
- [ ] Output clip is 10 minutes or under
- [ ] Output contains between 1 and 5 titled mini-chapters
- [ ] All highlights are actionable by the extraction criterion above — no generic summaries
- [ ] Translation node is skipped when input and output language match
- [ ] Output audio is correctly synthesised in Polish when Polish is selected
- [ ] Output audio is correctly synthesised in German when German is selected
- [ ] Failed API calls are retried with exponential backoff before the pipeline halts
- [ ] Output file plays natively on iPhone (.m4a format)
- [ ] Pipeline runs fully locally with no manual steps between URL input and audio output
