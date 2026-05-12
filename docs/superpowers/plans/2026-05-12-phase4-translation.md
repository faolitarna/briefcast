# Phase 4 Translation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wire multi-language output into the existing Briefcast pipeline via a `--lang` CLI flag, language-aware caching, per-language TTS voice selection, and input language validation.

**Architecture:** The extraction prompt already handles translation via `output_language` — no second LLM call needed. Phase 4 plumbs the language through the pipeline: `--lang` CLI arg → lang-aware cache path → `extract(output_language=...)` → `synthesise_chapters(lang=...)` → per-lang voice ID. A new `UnsupportedLanguage` error halts on unsupported input language detected from the Scribe transcript. The LLM wrapper switches to the OpenAI Responses API to enable `reasoning_effort="medium"`.

**Tech Stack:** Python `argparse`, LiteLLM Responses API (`openai/responses/gpt-5.4-mini`), ElevenLabs `eleven_multilingual_v2` TTS

---

## File Map

| Action | File | What changes |
|--------|------|-------------|
| Modify | `briefcast/tools/llm.py` | Responses API model prefix, `_REASONING_EFFORT` constant, add to completion call |
| Modify | `briefcast/errors.py` | Add `UnsupportedLanguage` |
| Modify | `briefcast/tools/elevenlabs.py` | Replace `_VOICE_ID` with `_VOICE_IDS` dict; add `lang` param to `synthesise_chapters()`; add `os` import |
| Modify | `main.py` | `argparse` for `--lang`; input language validation; wire `output_language`, lang-aware cache, `lang` to TTS |
| Modify | `tests/test_llm.py` | Update `assert_called_once_with` assertions; add `_REASONING_EFFORT` to imports; add new reasoning_effort test |
| Modify | `tests/test_elevenlabs.py` | Update voice test (rename `_VOICE_ID` → `_VOICE_IDS`); add lang/env-var tests |
| Modify | `tests/test_main.py` | Add `--lang`, `UnsupportedLanguage`, and wiring tests; update `_run_main` helper |

---

## Task 1: LLM — Responses API + reasoning_effort

**Files:**
- Modify: `briefcast/tools/llm.py`
- Modify: `tests/test_llm.py`

- [ ] **Step 1: Write a failing test for reasoning_effort**

Add to `tests/test_llm.py` — also add `_REASONING_EFFORT` to the existing import at the top:

```python
# Update existing import (line 12):
from briefcast.tools.llm import _DEFAULT_MODEL, _REASONING_EFFORT, _RETRY_WAITS, call_llm
```

Add new test function after the existing success-path tests:

```python
def test_call_llm_passes_reasoning_effort(monkeypatch):
    """reasoning_effort constant is forwarded to litellm.completion()."""
    monkeypatch.delenv("LLM_MODEL", raising=False)
    messages = [{"role": "user", "content": "hi"}]
    with patch("briefcast.tools.llm.litellm.completion") as mock_completion:
        mock_completion.return_value = _make_response("ok")
        call_llm(messages)
    assert mock_completion.call_args.kwargs["reasoning_effort"] == _REASONING_EFFORT
```

- [ ] **Step 2: Run test to confirm it fails**

```bash
pytest tests/test_llm.py::test_call_llm_passes_reasoning_effort -v
```

Expected: `ImportError: cannot import name '_REASONING_EFFORT'`

- [ ] **Step 3: Implement in llm.py**

Replace lines 10–11 in `briefcast/tools/llm.py`:

```python
_DEFAULT_MODEL = "openai/responses/gpt-5.4-mini"
_REASONING_EFFORT = "medium"
```

Replace the `litellm.completion(...)` call inside the retry loop (line 33):

```python
            response = litellm.completion(
                model=resolved_model,
                messages=messages,
                reasoning_effort=_REASONING_EFFORT,
            )
```

- [ ] **Step 4: Update existing call assertions in test_llm.py**

Five tests assert `mock_completion.assert_called_once_with(model=..., messages=...)` — all need `reasoning_effort=_REASONING_EFFORT` added. Replace each assertion:

```python
# test_call_llm_returns_content_on_first_attempt
mock_completion.assert_called_once_with(
    model=_DEFAULT_MODEL, messages=messages, reasoning_effort=_REASONING_EFFORT
)

# test_call_llm_uses_explicit_model_argument
mock_completion.assert_called_once_with(
    model="anthropic/claude-3-haiku", messages=messages, reasoning_effort=_REASONING_EFFORT
)

# test_call_llm_uses_env_var_when_no_argument
mock_completion.assert_called_once_with(
    model="openai/gpt-4o-mini", messages=messages, reasoning_effort=_REASONING_EFFORT
)

# test_call_llm_falls_back_to_default_when_no_env_or_argument
mock_completion.assert_called_once_with(
    model=_DEFAULT_MODEL, messages=messages, reasoning_effort=_REASONING_EFFORT
)

# test_explicit_model_overrides_env_var
mock_completion.assert_called_once_with(
    model="anthropic/claude-3-haiku", messages=messages, reasoning_effort=_REASONING_EFFORT
)
```

- [ ] **Step 5: Run all llm tests**

```bash
pytest tests/test_llm.py -v
```

Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add briefcast/tools/llm.py tests/test_llm.py
git commit -m "feat(llm): switch to Responses API with reasoning_effort=medium"
```

---

## Task 2: errors.py — UnsupportedLanguage

**Files:**
- Modify: `briefcast/errors.py`

- [ ] **Step 1: Add UnsupportedLanguage**

Append to `briefcast/errors.py`:

```python
class UnsupportedLanguage(ValueError):
    """Input podcast language not in supported set (EN/PL/DE) — non-retryable."""
```

- [ ] **Step 2: Commit**

```bash
git add briefcast/errors.py
git commit -m "feat(errors): add UnsupportedLanguage"
```

---

## Task 3: elevenlabs.py — per-language voice selection

**Files:**
- Modify: `briefcast/tools/elevenlabs.py`
- Modify: `tests/test_elevenlabs.py`

- [ ] **Step 1: Write failing tests**

Add to `tests/test_elevenlabs.py`:

```python
def test_synthesise_chapters_uses_en_voice_by_default(tmp_path):
    """lang='EN' selects the EN fallback voice ID."""
    from briefcast.tools.elevenlabs import synthesise_chapters, _VOICE_IDS

    client = _make_client()
    with patch(PATCH_CLIENT, return_value=client):
        synthesise_chapters([_make_chapter()], tmp_path, lang="EN")

    call_kwargs = client.text_to_speech.convert.call_args.kwargs
    assert call_kwargs["voice_id"] == _VOICE_IDS["EN"]


def test_synthesise_chapters_env_var_overrides_fallback_voice(tmp_path, monkeypatch):
    """ELEVENLABS_VOICE_PL env var takes precedence over fallback dict."""
    from briefcast.tools.elevenlabs import synthesise_chapters

    monkeypatch.setenv("ELEVENLABS_VOICE_PL", "custom-pl-voice-id")
    client = _make_client()
    with patch(PATCH_CLIENT, return_value=client):
        synthesise_chapters([_make_chapter()], tmp_path, lang="PL")

    call_kwargs = client.text_to_speech.convert.call_args.kwargs
    assert call_kwargs["voice_id"] == "custom-pl-voice-id"


def test_synthesise_chapters_raises_tts_failed_when_no_voice_configured(tmp_path, monkeypatch):
    """TTSFailed raised (before API call) when no voice ID configured for language."""
    from briefcast.tools.elevenlabs import synthesise_chapters

    monkeypatch.delenv("ELEVENLABS_VOICE_PL", raising=False)
    client = _make_client()
    with patch(PATCH_CLIENT, return_value=client):
        with pytest.raises(TTSFailed, match="ELEVENLABS_VOICE_PL"):
            synthesise_chapters([_make_chapter()], tmp_path, lang="PL")

    client.text_to_speech.convert.assert_not_called()
```

- [ ] **Step 2: Run to confirm failures**

```bash
pytest tests/test_elevenlabs.py::test_synthesise_chapters_uses_en_voice_by_default \
       tests/test_elevenlabs.py::test_synthesise_chapters_env_var_overrides_fallback_voice \
       tests/test_elevenlabs.py::test_synthesise_chapters_raises_tts_failed_when_no_voice_configured -v
```

Expected: all FAIL with `ImportError` or `TypeError`.

- [ ] **Step 3: Implement in elevenlabs.py**

Add `import os` at the top of `briefcast/tools/elevenlabs.py` (after `import time`).

Replace the `_VOICE_ID` constant (line 19) with the dict and a resolver function:

```python
_VOICE_IDS: dict[str, str] = {
    "EN": "Z3R5wn05IrDiVCyEkUrK",
    "PL": "",  # set ELEVENLABS_VOICE_PL env var
    "DE": "",  # set ELEVENLABS_VOICE_DE env var
}


def _resolve_voice_id(lang: str) -> str:
    voice_id = os.environ.get(f"ELEVENLABS_VOICE_{lang}") or _VOICE_IDS.get(lang, "")
    if not voice_id:
        raise TTSFailed(
            f"No voice ID configured for lang={lang}. "
            f"Set ELEVENLABS_VOICE_{lang} env var."
        )
    return voice_id
```

Update `synthesise_chapters()` signature and voice resolution:

```python
def synthesise_chapters(chapters: list[Chapter], work_dir: Path, lang: str = "EN") -> list[Path]:
    """Synthesise each chapter to an MP3 file in work_dir.

    TTS text = title + newline + script (title spoken before content).
    Skips chapters whose cache file already exists.
    """
    voice_id = _resolve_voice_id(lang)
    work_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for i, chapter in enumerate(chapters):
        # ... rest of loop unchanged, but pass voice_id to _call_tts
```

Update `_call_tts` signature and the `client.text_to_speech.convert` call to accept `voice_id`:

```python
def _call_tts(text: str, output_path: Path, voice_id: str) -> None:
    client = _get_client()
    last_error: Exception | None = None
    attempts = 1 + len(_RETRY_WAITS)

    for attempt, wait in enumerate(([0] + _RETRY_WAITS), start=1):
        if wait:
            print(f"[TTS] retrying in {wait}s (attempt {attempt}/{attempts})...")
            time.sleep(wait)
        try:
            audio = client.text_to_speech.convert(
                voice_id=voice_id,
                text=text,
                model_id=_TTS_MODEL,
                output_format="mp3_44100_128",
            )
            output_path.write_bytes(b"".join(audio))
            return
        except ApiError as e:
            if _is_quota_exceeded(e):
                raise QuotaExceeded(str(e)) from e
            print(f"[TTS] attempt {attempt}/{attempts} failed: {e.status_code} {e.body}")
            last_error = TTSFailed(str(e))
        except (ConnectionError, TimeoutError) as e:
            print(f"[TTS] attempt {attempt}/{attempts} failed: {e}")
            last_error = TTSFailed(str(e))

    raise TTSFailed(f"TTS failed after {attempts} attempts: {last_error}") from last_error
```

Update the `_call_tts` call inside the `synthesise_chapters` loop:

```python
        _call_tts(text, cache_path, voice_id)
```

- [ ] **Step 4: Fix the broken existing voice test**

`test_synthesise_chapters_uses_correct_voice_and_model` imports `_VOICE_ID` (no longer exists). Update it:

```python
def test_synthesise_chapters_uses_correct_voice_and_model(tmp_path):
    """EN voice ID and model ID match configured constants."""
    from briefcast.tools.elevenlabs import synthesise_chapters, _VOICE_IDS, _TTS_MODEL

    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        synthesise_chapters([_make_chapter()], tmp_path, lang="EN")

    call_kwargs = client.text_to_speech.convert.call_args.kwargs
    assert call_kwargs["voice_id"] == _VOICE_IDS["EN"]
    assert call_kwargs["model_id"] == _TTS_MODEL
```

- [ ] **Step 5: Run all elevenlabs tests**

```bash
pytest tests/test_elevenlabs.py -v
```

Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add briefcast/tools/elevenlabs.py tests/test_elevenlabs.py
git commit -m "feat(elevenlabs): per-language voice selection via env vars"
```

---

## Task 4: main.py — --lang flag, validation, wiring

**Files:**
- Modify: `main.py`
- Modify: `tests/test_main.py`

- [ ] **Step 1: Update _run_main helper and add new failing tests**

In `tests/test_main.py`, add `UnsupportedLanguage` to the existing imports:

```python
from briefcast.errors import AssembleFailed, LLMFailed, NoHighlightsFound, TTSFailed, UnsupportedLanguage
```

Update `_run_main` to accept `transcript_language_code` and pass `argv` list directly (no changes to existing calls needed — default `"en"` matches current stub):

```python
def _run_main(
    argv,
    mock_download=None,
    mock_transcribe=None,
    mock_extract=None,
    mock_synthesise=None,
    mock_assemble=None,
    transcript_language_code="en",
):
    transcript_stub = {
        "text": "some transcript text",
        "language_code": transcript_language_code,
        "words": [],
    }

    dl = mock_download or MagicMock(return_value=Path("/tmp/audio.webm"))
    tr = mock_transcribe or MagicMock(return_value=transcript_stub)
    ex = mock_extract or MagicMock(return_value=[_make_chapter()])
    sy = mock_synthesise or MagicMock(return_value=[Path("/tmp/ch_0.mp3")])
    asm = mock_assemble or MagicMock(return_value=Path("/tmp/output.m4a"))

    captured = []

    def fake_print(*args, **kwargs):
        captured.append(" ".join(str(a) for a in args))

    with (
        patch("sys.argv", ["main.py"] + list(argv)),
        patch("briefcast.tools.youtube.download_audio", dl),
        patch("briefcast.tools.elevenlabs.transcribe", tr),
        patch("briefcast.tools.extractor.extract", ex),
        patch("briefcast.tools.elevenlabs.synthesise_chapters", sy),
        patch("briefcast.tools.ffmpeg.concat_to_m4a", asm),
        patch("builtins.print", fake_print),
        patch("pathlib.Path.mkdir"),
    ):
        try:
            runpy.run_path(_MAIN, run_name="__main__")
        except SystemExit as exc:
            return captured, exc.code

    return captured, None
```

Add new tests at the end of the file:

```python
# ---------------------------------------------------------------------------
# --lang flag — output_language wiring
# ---------------------------------------------------------------------------


def test_lang_defaults_to_en_passes_english_to_extract():
    """Without --lang, extract() receives output_language='English'."""
    mock_extract = MagicMock(return_value=[_make_chapter()])
    _run_main(argv=["https://youtu.be/abc"], mock_extract=mock_extract)
    _, call_kwargs = mock_extract.call_args
    assert call_kwargs.get("output_language") == "English"


def test_lang_pl_passes_polish_to_extract():
    """--lang PL → extract() receives output_language='Polish'."""
    mock_extract = MagicMock(return_value=[_make_chapter()])
    _run_main(argv=["https://youtu.be/abc", "--lang", "PL"], mock_extract=mock_extract)
    _, call_kwargs = mock_extract.call_args
    assert call_kwargs.get("output_language") == "Polish"


def test_lang_de_passes_german_to_extract():
    """--lang DE → extract() receives output_language='German'."""
    mock_extract = MagicMock(return_value=[_make_chapter()])
    _run_main(argv=["https://youtu.be/abc", "--lang", "DE"], mock_extract=mock_extract)
    _, call_kwargs = mock_extract.call_args
    assert call_kwargs.get("output_language") == "German"


def test_lang_pl_passes_lang_to_synthesise_chapters():
    """--lang PL → synthesise_chapters() receives lang='PL'."""
    mock_synthesise = MagicMock(return_value=[Path("/tmp/ch_0.mp3")])
    _run_main(argv=["https://youtu.be/abc", "--lang", "PL"], mock_synthesise=mock_synthesise)
    _, call_kwargs = mock_synthesise.call_args
    assert call_kwargs.get("lang") == "PL"


def test_lang_en_cache_path_contains_chapters_en():
    """Default lang=EN → extract() cache path ends in chapters_en.json."""
    mock_extract = MagicMock(return_value=[_make_chapter()])
    _run_main(argv=["https://youtu.be/abc"], mock_extract=mock_extract)
    positional_args, _ = mock_extract.call_args
    assert "chapters_en.json" in str(positional_args[1])


def test_lang_pl_cache_path_contains_chapters_pl():
    """--lang PL → extract() cache path ends in chapters_pl.json."""
    mock_extract = MagicMock(return_value=[_make_chapter()])
    _run_main(argv=["https://youtu.be/abc", "--lang", "PL"], mock_extract=mock_extract)
    positional_args, _ = mock_extract.call_args
    assert "chapters_pl.json" in str(positional_args[1])


# ---------------------------------------------------------------------------
# Input language validation
# ---------------------------------------------------------------------------


def test_unsupported_input_language_exits_1():
    """Transcript with unsupported language_code halts pipeline with exit 1."""
    _, code = _run_main(
        argv=["https://youtu.be/abc"],
        transcript_language_code="es",
    )
    assert code == 1


def test_unsupported_input_language_prints_error():
    """Unsupported input language prints a message containing the detected code."""
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        transcript_language_code="es",
    )
    assert any("ES" in line or "not supported" in line.lower() for line in lines)


def test_unsupported_input_language_does_not_call_extract():
    """Pipeline halts before extract() when input language is unsupported."""
    mock_extract = MagicMock(return_value=[_make_chapter()])
    _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=mock_extract,
        transcript_language_code="es",
    )
    mock_extract.assert_not_called()
```

- [ ] **Step 2: Run new tests to confirm they fail**

```bash
pytest tests/test_main.py::test_lang_defaults_to_en_passes_english_to_extract \
       tests/test_main.py::test_lang_pl_passes_polish_to_extract \
       tests/test_main.py::test_lang_pl_passes_lang_to_synthesise_chapters \
       tests/test_main.py::test_lang_en_cache_path_contains_chapters_en \
       tests/test_main.py::test_unsupported_input_language_exits_1 -v
```

Expected: all FAIL (pipeline doesn't have --lang yet).

- [ ] **Step 3: Implement main.py**

Replace the full contents of `main.py`:

```python
import argparse
import hashlib
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # load .env before any SDK imports read env vars

from briefcast.errors import AssembleFailed, LLMFailed, NoHighlightsFound, TTSFailed, UnsupportedLanguage
from briefcast.tools.elevenlabs import synthesise_chapters, transcribe
from briefcast.tools.extractor import extract
from briefcast.tools.ffmpeg import concat_to_m4a
from briefcast.tools.youtube import download_audio

# DEV ONLY — remove before v1
DEV_TRIM = True

_SUPPORTED_LANGS = {"EN", "PL", "DE"}
_LANG_NAMES = {"EN": "English", "PL": "Polish", "DE": "German"}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument("url", nargs="?")
    parser.add_argument("--lang", choices=["EN", "PL", "DE"], default="EN")
    args = parser.parse_args()

    if not args.url:
        print("Usage: python main.py <youtube-url> [--lang EN|PL|DE]")
        sys.exit(1)

    url = args.url
    lang = args.lang

    if DEV_TRIM:
        print("[DEV] Trimming to 120s — remove DEV_TRIM before v1")

    url_hash = hashlib.sha256(url.encode()).hexdigest()[:16]

    work_dir = Path("tmp") / url_hash
    work_dir.mkdir(parents=True, exist_ok=True)

    print(f"Downloading: {url}")
    path = download_audio(url, work_dir, dev_trim=DEV_TRIM)
    print(f"Saved to: {path}")

    print("Transcribing...")
    transcript = transcribe(path)
    word_count = sum(
        1 for w in transcript.get("words", []) if w.get("type") == "word"
    )
    input_lang = transcript.get("language_code", "").upper()
    print(f"Done — language: {transcript.get('language_code')}, words: {word_count}")

    if input_lang not in _SUPPORTED_LANGS:
        print(f"Unsupported input language: '{input_lang}'. Supported: EN, PL, DE")
        sys.exit(1)

    print("Extracting highlights...")
    try:
        chapters = extract(
            transcript["text"],
            work_dir / f"chapters_{lang.lower()}.json",
            output_language=_LANG_NAMES[lang],
        )
    except NoHighlightsFound as exc:
        print(f"No highlights found: {exc}")
        sys.exit(0)
    except LLMFailed as exc:
        print(f"Extraction failed: {exc}")
        sys.exit(1)

    print(f"Synthesising {len(chapters)} chapter(s)...")
    try:
        chapter_paths = synthesise_chapters(chapters, work_dir, lang=lang)
    except TTSFailed as exc:
        print(f"TTS failed: {exc}")
        sys.exit(1)

    print("Assembling audio...")
    try:
        output_path = concat_to_m4a(chapter_paths, work_dir / "output.m4a")
    except AssembleFailed as exc:
        print(f"Assembly failed: {exc}")
        sys.exit(1)

    print(f"Done: {output_path}")
```

- [ ] **Step 4: Run full test suite**

```bash
pytest -v
```

Expected: all pass. The existing `test_no_args_exits_1` still passes because `args.url` is falsy → `sys.exit(1)`. The existing `test_no_args_prints_usage` still passes because the manual `print("Usage:...")` fires before exit.

- [ ] **Step 5: Commit**

```bash
git add main.py tests/test_main.py
git commit -m "feat(phase4): wire --lang flag, input language validation, per-lang cache and TTS"
```

---

## Self-Review

**Spec coverage:**
- [x] `--lang EN|PL|DE` CLI flag with default EN — Task 4
- [x] Input language validation from transcript `language_code` — Task 4
- [x] `output_language` passed to `extract()` — Task 4
- [x] Lang-aware cache path — Task 4
- [x] Per-language TTS voice via env vars — Task 3
- [x] `UnsupportedLanguage` error — Task 2
- [x] `reasoning_effort="medium"` via Responses API — Task 1
- [x] `test_elevenlabs.py:88` broken import fixed — Task 3 Step 4

**Gaps checked:**
- The extractor's `output_language` param already existed and is tested. No changes needed there.
- `eleven_multilingual_v2` already handles PL/DE audio. No changes needed to TTS model.
- `_run_main` helper updated with `transcript_language_code` param — existing tests unaffected (default is `"en"`).

**Type consistency:**
- `synthesise_chapters(chapters, work_dir, lang="EN")` — used consistently in Task 3 (impl) and Task 4 (tests + main.py)
- `_VOICE_IDS` dict — imported in tests as `_VOICE_IDS`, matches impl
- `_REASONING_EFFORT` constant — imported in tests, used in impl and test assertions
