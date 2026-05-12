# Phase 4: Translation — Design

**Date:** 2026-05-12  
**Status:** Approved

## Overview

Wire multi-language output into the existing pipeline. Core extraction+translation logic already exists in `extract_highlights.txt` (via `output_language` param). Phase 4 connects it end-to-end: CLI flag → language-aware cache → translated extraction → correct TTS voice.

## What Already Exists

| Component | Status |
|-----------|--------|
| `extractor.py` — `output_language` param | Done |
| `extract_highlights.txt` — EN/PL/DE translation in prompt | Done |
| `test_extractor.py` — `output_language` tests | Done |
| `eleven_multilingual_v2` TTS model | Done |
| `test_main.py` — `language_code` in transcript stub | Done |

## Data Flow

```
python main.py <url> --lang PL

  → download audio
  → transcribe  →  language_code (e.g. "en") from Scribe
                →  normalise to uppercase ("EN")
                →  validate: must be EN | PL | DE
                →  if not → UnsupportedLanguage, halt
  → extract     →  output_language="Polish"
                →  cache: chapters_pl.json (lang-aware)
                →  Chapter objects with PL title+script, original EN quotes
  → TTS         →  voice_id from ELEVENLABS_VOICE_PL env var (fallback to hardcoded)
  → assemble    →  output.m4a
```

Translation is skipped implicitly — the extractor writes output in target language regardless of source. No second LLM call needed.

## Changes Required

### 1. `briefcast/tools/llm.py`
Switch to Responses API for reasoning support:

```python
_DEFAULT_MODEL = "openai/responses/gpt-5.4-mini"  # was: openai/gpt-5.4-mini
_REASONING_EFFORT = "medium"
```

Add `reasoning_effort` to the completion call:
```python
response = litellm.completion(
    model=resolved_model,
    messages=messages,
    reasoning_effort=_REASONING_EFFORT,
)
```

`reasoning_effort` only applies to models that support it (o-series, gpt-5.x). LiteLLM normalises the Responses API response to the same shape — `response.choices[0].message.content` unchanged.

### 2. `briefcast/errors.py`
Add `UnsupportedLanguage(ValueError)` — non-retryable, halt immediately.

### 2. `briefcast/tools/elevenlabs.py`
Replace single `_VOICE_ID` constant with per-language dict:

```python
_VOICE_IDS: dict[str, str] = {
    "EN": "Z3R5wn05IrDiVCyEkUrK",  # existing
    "PL": "<pl-voice-id>",           # configure via ELEVENLABS_VOICE_PL
    "DE": "<de-voice-id>",           # configure via ELEVENLABS_VOICE_DE
}
```

`synthesise_chapters()` gains `lang: str = "EN"` param. Voice resolved:
```python
voice_id = os.environ.get(f"ELEVENLABS_VOICE_{lang}") or _VOICE_IDS[lang]
```

### 3. `main.py`
- Add `argparse` with `--lang` (choices: `EN`, `PL`, `DE`; default: `EN`)
- Map lang to full name: `{"EN": "English", "PL": "Polish", "DE": "German"}`
- After transcribe: validate `language_code.upper()` in supported set → raise `UnsupportedLanguage`
- Pass `output_language` to `extract()`
- Pass lang-aware cache path: `work_dir / f"chapters_{lang.lower()}.json"`
- Pass `lang` to `synthesise_chapters()`

### 4. Cache (lang-aware)
`chapters.json` → `chapters_en.json` / `chapters_pl.json` / `chapters_de.json`  
Prevents re-run with different `--lang` from reusing wrong-language cache.

## Error Handling

| Error | Retryable | Trigger |
|-------|-----------|---------|
| `UnsupportedLanguage` | No | `language_code` from Scribe not in EN/PL/DE |
| `LLMFailed` | Yes (existing) | Extraction/translation LLM call fails |

## Testing

### New tests
- `UnsupportedLanguage` raised for unsupported `language_code` in `test_main.py`
- `test_elevenlabs.py` — voice selected by lang; env var overrides fallback
- `test_main.py` — `--lang PL` passes `"Polish"` to `extract()` and `"PL"` to `synthesise_chapters()`
- `test_llm.py` — `reasoning_effort="medium"` passed in completion call

### Updated tests
- `test_elevenlabs.py:88` — currently asserts `voice_id == _VOICE_ID` (single constant); update to match new per-lang structure
- `test_llm.py` — update model default assertion to `openai/responses/gpt-5.4-mini`

## Out of Scope

- Voice ID selection for PL and DE — done manually, set via env vars before running
- Any new prompt changes — extraction prompt already handles EN/PL/DE
- Streaming, batching, or non-YouTube sources

## Demo

```bash
python main.py https://youtube.com/... --lang PL
# → output.m4a with Polish audio
```
