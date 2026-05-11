# Phase 3: Audio Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend the pipeline to produce a playable `.m4a` highlight reel from extracted chapters (EN only).

**Architecture:** `main.py` creates `tmp/<url_hash>/` and passes explicit paths to each tool. `synthesise()` is added to `elevenlabs.py` (all ElevenLabs calls in one file). `ffmpeg.py` handles concat + loudnorm + AAC encoding. Chapter printing is replaced by audio output.

**Tech Stack:** ElevenLabs Python SDK (TTS), ffmpeg (subprocess), Python pathlib, pytest + unittest.mock

---

## File Map

| File | Action | Responsibility |
|------|--------|---------------|
| `briefcast/errors.py` | Modify | Add `TTSFailed`, `AssembleFailed` |
| `briefcast/tools/youtube.py` | Modify | `output_dir: str` → `work_dir: Path`; `_find_cached` uses `Path` |
| `briefcast/tools/extractor.py` | Modify | `url_hash: str` → `cache_path: Path`; remove `_TMP` |
| `briefcast/tools/elevenlabs.py` | Modify | Add `synthesise()` function |
| `briefcast/tools/ffmpeg.py` | Create | `assemble()` — concat + loudnorm + AAC-LC |
| `main.py` | Modify | Wire full pipeline; work_dir convention; remove chapter printing |
| `tests/test_youtube.py` | Modify | Update for `work_dir: Path` param |
| `tests/test_extractor.py` | Modify | Update for `cache_path: Path` param; remove `_TMP` patches |
| `tests/test_elevenlabs.py` | Create | Tests for `synthesise()` |
| `tests/test_ffmpeg.py` | Create | Tests for `assemble()` |
| `tests/test_main.py` | Modify | Add synthesise/assemble mocks; replace chapter-print tests with audio-output tests |
| `AGENTS.md` | Done | Removed stale `pipeline.py` reference |
| `docs/superpowers/specs/2026-05-11-phase3-audio-pipeline-design.md` | Done | Updated to reflect elevenlabs.py decision |

---

## Task 1: Add TTSFailed and AssembleFailed errors

**Files:**
- Modify: `briefcast/errors.py`

- [ ] **Step 1: Add the two new exception classes**

Open `briefcast/errors.py` and append:

```python
class TTSFailed(Exception):
    """ElevenLabs TTS error — retryable for transient API failures."""


class AssembleFailed(Exception):
    """ffmpeg encoding error — non-retryable."""
```

- [ ] **Step 2: Verify import works**

```bash
python -c "from briefcast.errors import TTSFailed, AssembleFailed; print('ok')"
```
Expected: `ok`

- [ ] **Step 3: Run existing tests to confirm no regression**

```bash
pytest -x -q
```
Expected: all pass.

- [ ] **Step 4: Commit**

```bash
git add briefcast/errors.py AGENTS.md docs/superpowers/specs/2026-05-11-phase3-audio-pipeline-design.md
git commit -m "feat(phase3): add TTSFailed, AssembleFailed errors; update AGENTS.md"
```

---

## Task 2: Refactor youtube.py — `output_dir: str` → `work_dir: Path`

**Files:**
- Modify: `briefcast/tools/youtube.py`
- Modify: `tests/test_youtube.py`

- [ ] **Step 1: Write the failing tests**

In `tests/test_youtube.py`, replace the `output_dir=str(tmp_path)` calls with `work_dir=tmp_path` (passing `Path` directly) and update `_find_cached` calls to pass `Path`:

```python
# Replace all occurrences of:
#   download_audio(FAKE_URL, output_dir=str(tmp_path))
# with:
#   download_audio(FAKE_URL, work_dir=tmp_path)

# Replace _find_cached(str(tmp_path), ...) with _find_cached(tmp_path, ...)
# Replace assert result == str(tmp_path / "...") with assert result == tmp_path / "..."
```

Full updated test file — replace the entire contents of `tests/test_youtube.py`:

```python
"""Tests for briefcast/tools/youtube.py.

Design principles used here:
- One behaviour per test — if a test fails you know exactly what broke.
- Test names are sentences: test_<what happens>_when_<condition>.
- No real network calls — yt_dlp.YoutubeDL is always mocked.
- pytest.mark.parametrize for pure functions (avoids copy-paste).
- tmp_path fixture (built into pytest) for throwaway directories.
"""

import os
from pathlib import Path

import pytest
from unittest.mock import patch

from briefcast.tools.youtube import download_audio, _find_cached


# ---------------------------------------------------------------------------
# _find_cached — pure filesystem lookup, no network
# ---------------------------------------------------------------------------

def test_find_cached_returns_path_when_file_exists(tmp_path):
    """When a file with the matching title stem exists, return its full path."""
    (tmp_path / "My Video.webm").touch()

    result = _find_cached(tmp_path, "My Video")

    assert result == tmp_path / "My Video.webm"


def test_find_cached_returns_none_when_no_match(tmp_path):
    """When no file matches the title, return None."""
    (tmp_path / "Other Video.webm").touch()

    result = _find_cached(tmp_path, "My Video")

    assert result is None


def test_find_cached_returns_none_for_empty_dir(tmp_path):
    """An empty directory has no matches — should not crash."""
    result = _find_cached(tmp_path, "My Video")

    assert result is None


@pytest.mark.parametrize("title", [
    "My Podcast [HD]",
    "What*Ever",
    "Question?Mark",
    "All [Special]*Chars?Here",
])
def test_find_cached_handles_special_characters(tmp_path, title):
    """Titles with glob-special characters ([ ] * ?) must match exactly.

    This is the scenario that was broken with the old glob_escape approach.
    Now we use Path.iterdir() + stem comparison — no escaping needed.
    """
    (tmp_path / f"{title}.m4a").touch()

    result = _find_cached(tmp_path, title)

    assert result == tmp_path / f"{title}.m4a"


def test_find_cached_ignores_partial_stem_match(tmp_path):
    """A file whose stem is a substring of the title must not match."""
    (tmp_path / "My Video Extended.webm").touch()

    result = _find_cached(tmp_path, "My Video")

    assert result is None


# ---------------------------------------------------------------------------
# download_audio — side-effectful, wraps yt_dlp
# ---------------------------------------------------------------------------

PATCH_TARGET = "briefcast.tools.youtube.yt_dlp.YoutubeDL"
FAKE_URL = "https://www.youtube.com/watch?v=fake"


def test_returns_cached_file_without_downloading(tmp_path, make_ydl_context):
    """If a file with the video title already exists, return it immediately.

    extract_info is only called once (metadata) — the cache hit causes an
    early return before the download call.
    """
    ctx = make_ydl_context(title="My Video")
    cached_file = tmp_path / "My Video.webm"
    cached_file.touch()

    with patch(PATCH_TARGET, return_value=ctx):
        result = download_audio(FAKE_URL, work_dir=tmp_path)

    assert result == cached_file
    ctx.extract_info.assert_called_once()


def test_downloads_when_cache_miss(tmp_path, make_ydl_context):
    """When no cached file exists, perform the download and return the path
    reported by prepare_filename.
    """
    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]

    with patch(PATCH_TARGET, return_value=ctx):
        result = download_audio(FAKE_URL, work_dir=tmp_path)

    assert result == expected_path


def test_raises_value_error_when_metadata_returns_none(tmp_path, make_ydl_context):
    """If extract_info returns None during the metadata fetch, raise ValueError."""
    ctx = make_ydl_context()
    ctx.extract_info.return_value = None

    with patch(PATCH_TARGET, return_value=ctx):
        with pytest.raises(ValueError, match="Could not retrieve video info"):
            download_audio(FAKE_URL, work_dir=tmp_path)


def test_raises_value_error_when_download_returns_none(tmp_path, make_ydl_context):
    """If extract_info returns None during the actual download, raise ValueError."""
    ctx = make_ydl_context(title="My Video")
    ctx.extract_info.side_effect = [{"title": "My Video"}, None]

    with patch(PATCH_TARGET, return_value=ctx):
        with pytest.raises(ValueError, match="Download failed"):
            download_audio(FAKE_URL, work_dir=tmp_path)


def test_creates_work_dir_if_missing(tmp_path, make_ydl_context):
    """work_dir is created if it does not exist."""
    new_dir = tmp_path / "deep" / "subdir"
    assert not new_dir.exists()

    expected_path = new_dir / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]

    with patch(PATCH_TARGET, return_value=ctx):
        download_audio(FAKE_URL, work_dir=new_dir)

    assert new_dir.is_dir()


def test_dev_trim_adds_range_and_keyframe_options(tmp_path, make_ydl_context):
    """When dev_trim=True, ydl_opts must include download_ranges and force_keyframes_at_cuts."""
    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]

    captured_opts: list[dict] = []

    def capturing_constructor(opts):
        captured_opts.append(opts)
        return ctx

    with patch(PATCH_TARGET, side_effect=capturing_constructor):
        download_audio(FAKE_URL, work_dir=tmp_path, dev_trim=True)

    opts = captured_opts[0]
    assert "download_ranges" in opts
    assert callable(opts["download_ranges"])
    assert opts["force_keyframes_at_cuts"] is True


def test_dev_trim_not_set_by_default(tmp_path, make_ydl_context):
    """Without dev_trim, trim options must be absent from ydl_opts."""
    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]

    captured_opts: list[dict] = []

    def capturing_constructor(opts):
        captured_opts.append(opts)
        return ctx

    with patch(PATCH_TARGET, side_effect=capturing_constructor):
        download_audio(FAKE_URL, work_dir=tmp_path)

    opts = captured_opts[0]
    assert "download_ranges" not in opts
    assert "force_keyframes_at_cuts" not in opts
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
pytest tests/test_youtube.py -x -q
```
Expected: FAIL — `download_audio() got unexpected keyword argument 'work_dir'` (or similar).

- [ ] **Step 3: Update youtube.py**

Replace the entire contents of `briefcast/tools/youtube.py`:

```python
from pathlib import Path

import yt_dlp


def download_audio(url: str, work_dir: Path, dev_trim: bool = False) -> Path:
    """Download audio from a YouTube URL into work_dir. Returns the output file path.

    Caches to work_dir — skips download if the file already exists.
    """
    work_dir.mkdir(parents=True, exist_ok=True)

    ydl_opts = {
        "format": "bestaudio[ext=webm]/bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": str(work_dir / "%(title)s.%(ext)s"),
        "quiet": True,
    }

    # TODO: DEV ONLY — remove before v1
    if dev_trim:
        ydl_opts["download_ranges"] = lambda _, __: [{"start_time": 0, "end_time": 120}]
        ydl_opts["force_keyframes_at_cuts"] = True

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:  # type: ignore[arg-type]
        info = ydl.extract_info(url, download=False)
        if info is None:
            raise ValueError(f"Could not retrieve video info for: {url}")

        cached = _find_cached(work_dir, info.get("title") or "")
        if cached:
            return cached

        info = ydl.extract_info(url, download=True)
        if info is None:
            raise ValueError(f"Download failed for: {url}")
        return Path(ydl.prepare_filename(info))


def _find_cached(work_dir: Path, title: str) -> Path | None:
    """Return path to cached file matching title (any extension), or None."""
    for p in work_dir.iterdir():
        if p.stem == title:
            return p
    return None
```

- [ ] **Step 4: Run tests to confirm they pass**

```bash
pytest tests/test_youtube.py -x -q
```
Expected: all pass.

- [ ] **Step 5: Run full suite**

```bash
pytest -x -q
```
Expected: all pass (test_main.py patches `briefcast.tools.youtube.download_audio` so won't break yet).

- [ ] **Step 6: Commit**

```bash
git add briefcast/tools/youtube.py tests/test_youtube.py
git commit -m "refactor(youtube): work_dir: Path replaces output_dir: str"
```

---

## Task 3: Refactor extractor.py — accept `cache_path: Path`

**Files:**
- Modify: `briefcast/tools/extractor.py`
- Modify: `tests/test_extractor.py`

- [ ] **Step 1: Write the failing tests**

Replace the entire contents of `tests/test_extractor.py`:

```python
"""Tests for briefcast/tools/extractor.py — highlight extraction with caching.

All tests mock call_llm; no real API calls are made.
"""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from briefcast.errors import LLMFailed, NoHighlightsFound
from briefcast.models import Chapter
from briefcast.tools.extractor import extract

_VALID_CHAPTER = {
    "title": "Use the 5-minute rule",
    "script": "Beat procrastination by committing to just five minutes of a task.",
    "quotes": ["just commit to five minutes"],
    "reasoning": "Concrete technique with a named method and clear action.",
}

_VALID_LLM_RESPONSE = json.dumps({"chapters": [_VALID_CHAPTER]})


def _make_llm_response(chapters: list[dict]) -> str:
    return json.dumps({"chapters": chapters})


# ---------------------------------------------------------------------------
# Cache hit
# ---------------------------------------------------------------------------


def test_cache_hit_returns_chapters_without_llm_call(tmp_path):
    """When cache_path already exists, return its contents without calling the LLM."""
    cache_path = tmp_path / "chapters.json"
    cache_path.write_text(json.dumps([_VALID_CHAPTER]), encoding="utf-8")

    with patch("briefcast.tools.extractor.call_llm") as mock_llm:
        chapters = extract("some transcript", cache_path)

    mock_llm.assert_not_called()
    assert len(chapters) == 1
    assert chapters[0].title == _VALID_CHAPTER["title"]


def test_cache_hit_preserves_all_fields(tmp_path):
    """Cache load round-trips all Chapter fields correctly."""
    cache_path = tmp_path / "chapters.json"
    cache_path.write_text(json.dumps([_VALID_CHAPTER]), encoding="utf-8")

    chapters = extract("transcript", cache_path)

    ch = chapters[0]
    assert ch.title == _VALID_CHAPTER["title"]
    assert ch.script == _VALID_CHAPTER["script"]
    assert ch.quotes == _VALID_CHAPTER["quotes"]
    assert ch.reasoning == _VALID_CHAPTER["reasoning"]


# ---------------------------------------------------------------------------
# Cache miss — success path
# ---------------------------------------------------------------------------


def test_cache_miss_calls_llm_once(tmp_path):
    """On a cache miss, call_llm is called exactly once."""
    with patch("briefcast.tools.extractor.call_llm", return_value=_VALID_LLM_RESPONSE) as mock_llm:
        extract("transcript text", tmp_path / "chapters.json")

    mock_llm.assert_called_once()


def test_successful_extraction_returns_chapters(tmp_path):
    """Successful extraction returns a list of Chapter instances."""
    with patch("briefcast.tools.extractor.call_llm", return_value=_VALID_LLM_RESPONSE):
        chapters = extract("transcript text", tmp_path / "chapters.json")

    assert isinstance(chapters, list)
    assert len(chapters) == 1
    assert isinstance(chapters[0], Chapter)


def test_successful_extraction_writes_cache(tmp_path):
    """After extraction, cache_path is written with valid JSON chapter data."""
    cache_path = tmp_path / "chapters.json"

    with patch("briefcast.tools.extractor.call_llm", return_value=_VALID_LLM_RESPONSE):
        extract("transcript text", cache_path)

    assert cache_path.exists()
    data = json.loads(cache_path.read_text())
    assert isinstance(data, list)
    assert data[0]["title"] == _VALID_CHAPTER["title"]


def test_cache_preserves_reasoning_and_quotes(tmp_path):
    """Cache write includes reasoning and quotes (used for debugging, not audio)."""
    cache_path = tmp_path / "chapters.json"

    with patch("briefcast.tools.extractor.call_llm", return_value=_VALID_LLM_RESPONSE):
        extract("transcript text", cache_path)

    data = json.loads(cache_path.read_text())
    assert data[0]["reasoning"] == _VALID_CHAPTER["reasoning"]
    assert data[0]["quotes"] == _VALID_CHAPTER["quotes"]


# ---------------------------------------------------------------------------
# Failure: empty chapters
# ---------------------------------------------------------------------------


def test_empty_chapters_raises_no_highlights_found(tmp_path):
    with patch("briefcast.tools.extractor.call_llm", return_value=_make_llm_response([])):
        with pytest.raises(NoHighlightsFound):
            extract("boring transcript", tmp_path / "chapters.json")


# ---------------------------------------------------------------------------
# Failure: too many chapters
# ---------------------------------------------------------------------------


def test_six_chapters_raises_llm_failed(tmp_path):
    six_chapters = [_VALID_CHAPTER.copy() for _ in range(6)]
    with patch("briefcast.tools.extractor.call_llm", return_value=_make_llm_response(six_chapters)):
        with pytest.raises(LLMFailed, match="6 chapters"):
            extract("transcript", tmp_path / "chapters.json")


def test_five_chapters_does_not_raise(tmp_path):
    five_chapters = [_VALID_CHAPTER.copy() for _ in range(5)]
    with patch("briefcast.tools.extractor.call_llm", return_value=_make_llm_response(five_chapters)):
        chapters = extract("transcript", tmp_path / "chapters.json")

    assert len(chapters) == 5


# ---------------------------------------------------------------------------
# Failure: word count exceeded
# ---------------------------------------------------------------------------


def test_word_count_over_1500_raises_llm_failed(tmp_path):
    long_script = " ".join(["word"] * 1501)
    chapter = {**_VALID_CHAPTER, "script": long_script}
    with patch("briefcast.tools.extractor.call_llm", return_value=_make_llm_response([chapter])):
        with pytest.raises(LLMFailed, match="1500 words"):
            extract("transcript", tmp_path / "chapters.json")


def test_word_count_exactly_1500_does_not_raise(tmp_path):
    script_1500 = " ".join(["word"] * 1500)
    chapter = {**_VALID_CHAPTER, "script": script_1500}
    with patch("briefcast.tools.extractor.call_llm", return_value=_make_llm_response([chapter])):
        chapters = extract("transcript", tmp_path / "chapters.json")

    assert len(chapters) == 1


def test_word_count_split_across_chapters(tmp_path):
    script = " ".join(["word"] * 751)
    two_chapters = [{**_VALID_CHAPTER, "script": script} for _ in range(2)]
    with patch("briefcast.tools.extractor.call_llm", return_value=_make_llm_response(two_chapters)):
        with pytest.raises(LLMFailed, match="1500 words"):
            extract("transcript", tmp_path / "chapters.json")


# ---------------------------------------------------------------------------
# Failure: JSON parse error
# ---------------------------------------------------------------------------


def test_invalid_json_raises_llm_failed(tmp_path):
    with patch("briefcast.tools.extractor.call_llm", return_value="not valid json {{{{"):
        with pytest.raises(LLMFailed, match="Invalid JSON"):
            extract("transcript", tmp_path / "chapters.json")


def test_missing_chapters_key_raises_llm_failed(tmp_path):
    with patch("briefcast.tools.extractor.call_llm", return_value='{"result": []}'):
        with pytest.raises(LLMFailed, match="Missing 'chapters' key"):
            extract("transcript", tmp_path / "chapters.json")


# ---------------------------------------------------------------------------
# LLMFailed from call_llm propagates
# ---------------------------------------------------------------------------


def test_llm_failed_from_call_llm_propagates(tmp_path):
    from briefcast.errors import LLMFailed as LF

    with patch("briefcast.tools.extractor.call_llm", side_effect=LF("upstream error")):
        with pytest.raises(LLMFailed, match="upstream error"):
            extract("transcript", tmp_path / "chapters.json")


# ---------------------------------------------------------------------------
# output_language
# ---------------------------------------------------------------------------


def test_default_output_language_is_english(tmp_path):
    with patch("briefcast.tools.extractor.call_llm", return_value=_VALID_LLM_RESPONSE) as mock_llm:
        extract("transcript", tmp_path / "chapters.json")

    prompt_content = mock_llm.call_args[0][0][0]["content"]
    assert "English" in prompt_content


def test_non_default_output_language_forwarded_to_prompt(tmp_path):
    with patch("briefcast.tools.extractor.call_llm", return_value=_VALID_LLM_RESPONSE) as mock_llm:
        extract("transcript", tmp_path / "chapters.json", output_language="Polish")

    prompt_content = mock_llm.call_args[0][0][0]["content"]
    assert prompt_content.count("Polish") >= 3


# ---------------------------------------------------------------------------
# Transcript brace collision
# ---------------------------------------------------------------------------


def test_transcript_with_braces_does_not_raise(tmp_path):
    """Braces in transcript must not crash str.format() in the prompt builder."""
    brace_transcript = "Speaker {John}: I use the {pomodoro} technique every day."
    with patch("briefcast.tools.extractor.call_llm", return_value=_VALID_LLM_RESPONSE) as mock_llm:
        extract(brace_transcript, tmp_path / "chapters.json")

    prompt_content = mock_llm.call_args[0][0][0]["content"]
    assert "{John}" in prompt_content
    assert "{pomodoro}" in prompt_content
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
pytest tests/test_extractor.py -x -q
```
Expected: FAIL — `extract() takes 2 positional arguments but got unexpected keyword` or type mismatch.

- [ ] **Step 3: Update extractor.py**

Replace the entire contents of `briefcast/tools/extractor.py`:

```python
import json
from pathlib import Path

from briefcast.errors import LLMFailed, NoHighlightsFound
from briefcast.models import Chapter
from briefcast.prompts import load_prompt
from briefcast.tools.llm import call_llm


def extract(
    transcript: str,
    cache_path: Path,
    output_language: str = "English",
) -> list[Chapter]:
    """Extract actionable highlights from transcript text.

    cache_path: caller-supplied path for the JSON cache (e.g. work_dir / "chapters.json").
    Results are written to cache_path after validation; re-run reads from cache.
    """
    if cache_path.exists():
        return _load_cache(cache_path)

    # Escape braces in transcript so str.format() doesn't choke on speaker labels,
    # timestamps, or JSON snippets that happen to contain {…} tokens.
    safe_transcript = transcript.replace("{", "{{").replace("}", "}}")
    prompt = load_prompt("extract_highlights").format(
        transcript=safe_transcript,
        output_language=output_language,
    )
    raw = call_llm([{"role": "user", "content": prompt}])

    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LLMFailed(f"Invalid JSON in LLM response: {exc}") from exc

    if "chapters" not in data:
        raise LLMFailed("Missing 'chapters' key in LLM response")

    chapters_data = data["chapters"]

    if not chapters_data:
        raise NoHighlightsFound("No actionable insights found")

    if len(chapters_data) > 5:
        raise LLMFailed(f"LLM returned {len(chapters_data)} chapters, max is 5")

    chapters = [
        Chapter(
            title=c["title"],
            script=c["script"],
            quotes=c["quotes"],
            reasoning=c["reasoning"],
        )
        for c in chapters_data
    ]

    total_words = sum(len(c.script.split()) for c in chapters)
    if total_words > 1500:
        raise LLMFailed(f"Chapter scripts exceed 1500 words: {total_words}")

    # Cache written only after all validation passes.
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(
            [
                {
                    "title": c.title,
                    "script": c.script,
                    "quotes": c.quotes,
                    "reasoning": c.reasoning,
                }
                for c in chapters
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    return chapters


def _load_cache(path: Path) -> list[Chapter]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        Chapter(
            title=c["title"],
            script=c["script"],
            quotes=c["quotes"],
            reasoning=c["reasoning"],
        )
        for c in data
    ]
```

- [ ] **Step 4: Run tests to confirm they pass**

```bash
pytest tests/test_extractor.py -x -q
```
Expected: all pass.

- [ ] **Step 5: Run full suite**

```bash
pytest -x -q
```
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add briefcast/tools/extractor.py tests/test_extractor.py
git commit -m "refactor(extractor): cache_path: Path replaces url_hash: str"
```

---

## Task 4: Add synthesise() to elevenlabs.py (TDD)

**Files:**
- Create: `tests/test_elevenlabs.py`
- Modify: `briefcast/tools/elevenlabs.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_elevenlabs.py`:

```python
"""Tests for briefcast/tools/elevenlabs.py — synthesise() function.

All tests mock the ElevenLabs client; no real API calls are made.
"""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from briefcast.errors import QuotaExceeded, TTSFailed
from briefcast.models import Chapter

PATCH_CLIENT = "briefcast.tools.elevenlabs._get_client"


def _make_chapter(
    title: str = "Use the 5-minute rule",
    script: str = "Commit to just five minutes of a task to beat procrastination.",
) -> Chapter:
    return Chapter(title=title, script=script, quotes=[], reasoning="")


def _make_client(audio_bytes: bytes = b"MP3DATA") -> MagicMock:
    """Build a mock ElevenLabs client whose TTS convert() returns audio bytes."""
    client = MagicMock()
    client.text_to_speech.convert.return_value = iter([audio_bytes])
    return client


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_synthesise_returns_one_path_per_chapter(tmp_path):
    """synthesise() returns a list with one Path per chapter, in order."""
    from briefcast.tools.elevenlabs import synthesise

    chapters = [_make_chapter(title="Alpha"), _make_chapter(title="Beta")]
    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        paths = synthesise(chapters, tmp_path)

    assert len(paths) == 2
    assert paths[0] == tmp_path / "ch_0.mp3"
    assert paths[1] == tmp_path / "ch_1.mp3"


def test_synthesise_writes_audio_bytes_to_file(tmp_path):
    """The bytes returned by the ElevenLabs client are written to ch_N.mp3."""
    from briefcast.tools.elevenlabs import synthesise

    client = _make_client(audio_bytes=b"FAKEMP3")

    with patch(PATCH_CLIENT, return_value=client):
        paths = synthesise([_make_chapter()], tmp_path)

    assert paths[0].read_bytes() == b"FAKEMP3"


def test_synthesise_tts_text_combines_title_and_script(tmp_path):
    """TTS text is '{title}\\n\\n{script}' — title spoken before script content."""
    from briefcast.tools.elevenlabs import synthesise

    chapter = _make_chapter(title="My Title", script="My script body.")
    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        synthesise([chapter], tmp_path)

    call_kwargs = client.text_to_speech.convert.call_args
    text_arg = call_kwargs.kwargs.get("text") or call_kwargs.args[0]
    assert text_arg == "My Title\n\nMy script body."


def test_synthesise_uses_correct_voice_and_model(tmp_path):
    """Voice ID and model ID match the configured constants."""
    from briefcast.tools.elevenlabs import synthesise, _VOICE_ID, _TTS_MODEL

    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        synthesise([_make_chapter()], tmp_path)

    call_kwargs = client.text_to_speech.convert.call_args.kwargs
    assert call_kwargs["voice_id"] == _VOICE_ID
    assert call_kwargs["model_id"] == _TTS_MODEL


# ---------------------------------------------------------------------------
# Cache hit
# ---------------------------------------------------------------------------


def test_synthesise_skips_api_when_cache_exists(tmp_path):
    """If ch_N.mp3 already exists, the ElevenLabs API is not called for that chapter."""
    from briefcast.tools.elevenlabs import synthesise

    cache_file = tmp_path / "ch_0.mp3"
    cache_file.write_bytes(b"CACHED")
    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        paths = synthesise([_make_chapter()], tmp_path)

    client.text_to_speech.convert.assert_not_called()
    assert paths[0] == cache_file


def test_synthesise_partial_cache_only_calls_api_for_missing(tmp_path):
    """With 2 chapters where ch_0.mp3 exists, only ch_1 triggers an API call."""
    from briefcast.tools.elevenlabs import synthesise

    (tmp_path / "ch_0.mp3").write_bytes(b"CACHED")
    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        synthesise([_make_chapter(title="A"), _make_chapter(title="B")], tmp_path)

    assert client.text_to_speech.convert.call_count == 1


# ---------------------------------------------------------------------------
# Char limit validation
# ---------------------------------------------------------------------------


def test_synthesise_raises_tts_failed_when_text_exceeds_2500_chars(tmp_path):
    """If title + script > 2500 chars, TTSFailed raised before any API call.

    This indicates a bug in prompt design upstream — not a transient error.
    """
    from briefcast.tools.elevenlabs import synthesise

    long_script = "x" * 2490
    chapter = _make_chapter(title="Title", script=long_script)
    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        with pytest.raises(TTSFailed, match="2500"):
            synthesise([chapter], tmp_path)

    client.text_to_speech.convert.assert_not_called()


def test_synthesise_allows_text_exactly_2500_chars(tmp_path):
    """Text of exactly 2500 chars is accepted (boundary is inclusive)."""
    from briefcast.tools.elevenlabs import synthesise

    # f"{title}\n\n{script}": "T"=1 + "\n\n"=2 + script = 2500 → script = 2497
    script = "x" * 2497
    chapter = _make_chapter(title="T", script=script)
    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        paths = synthesise([chapter], tmp_path)

    assert len(paths) == 1


# ---------------------------------------------------------------------------
# Retry on transient API error
# ---------------------------------------------------------------------------


def test_synthesise_retries_on_api_error_and_raises_tts_failed(tmp_path):
    """Transient ApiError causes retries; after 4 attempts total, TTSFailed is raised."""
    from briefcast.tools.elevenlabs import synthesise
    from elevenlabs.core import ApiError

    client = MagicMock()
    client.text_to_speech.convert.side_effect = ApiError(status_code=500, body="server error")

    with patch(PATCH_CLIENT, return_value=client):
        with patch("briefcast.tools.elevenlabs.time.sleep"):  # skip real waits
            with pytest.raises(TTSFailed):
                synthesise([_make_chapter()], tmp_path)

    assert client.text_to_speech.convert.call_count == 4  # 1 + 3 retries


def test_synthesise_raises_quota_exceeded_on_quota_error(tmp_path):
    """A quota_exceeded ApiError raises QuotaExceeded immediately (non-retryable)."""
    from briefcast.tools.elevenlabs import synthesise
    from elevenlabs.core import ApiError

    quota_error = ApiError(status_code=401, body={"detail": {"status": "quota_exceeded"}})
    client = MagicMock()
    client.text_to_speech.convert.side_effect = quota_error

    with patch(PATCH_CLIENT, return_value=client):
        with pytest.raises(QuotaExceeded):
            synthesise([_make_chapter()], tmp_path)

    assert client.text_to_speech.convert.call_count == 1  # no retry
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
pytest tests/test_elevenlabs.py -x -q
```
Expected: FAIL — `ImportError: cannot import name 'synthesise'` or `ImportError: cannot import name '_VOICE_ID'`.

- [ ] **Step 3: Add synthesise() to elevenlabs.py**

Append to `briefcast/tools/elevenlabs.py` (after the existing `transcribe` function):

```python
from briefcast.errors import TTSFailed  # add to existing imports at top of file
from briefcast.models import Chapter     # add to existing imports at top of file

_VOICE_ID = "Z3R5wn05IrDiVCyEkUrK"
_TTS_MODEL = "eleven_multilingual_v2"
_MAX_TTS_CHARS = 2500


def synthesise(chapters: list[Chapter], work_dir: Path) -> list[Path]:
    """Synthesise each chapter to an MP3 file in work_dir.

    TTS text = title + newline + script (title spoken before content).
    Skips chapters whose cache file already exists.
    """
    paths: list[Path] = []
    for i, chapter in enumerate(chapters):
        cache_path = work_dir / f"ch_{i}.mp3"
        if cache_path.exists():
            paths.append(cache_path)
            continue

        text = f"{chapter.title}\n\n{chapter.script}"
        if len(text) > _MAX_TTS_CHARS:
            raise TTSFailed(
                f"Chapter {i} text is {len(text)} chars, exceeds {_MAX_TTS_CHARS} limit"
            )

        _synthesise_with_retry(text, cache_path)
        paths.append(cache_path)

    return paths


def _synthesise_with_retry(text: str, output_path: Path) -> None:
    client = _get_client()
    last_error: Exception | None = None

    for _, wait in enumerate([0] + _RETRY_WAITS):
        if wait:
            time.sleep(wait)
        try:
            audio = client.text_to_speech.convert(
                voice_id=_VOICE_ID,
                text=text,
                model_id=_TTS_MODEL,
                output_format="mp3_44100_128",
            )
            output_path.write_bytes(b"".join(audio))
            return
        except ApiError as e:
            if _is_quota_exceeded(e):
                raise QuotaExceeded(str(e)) from e
            last_error = TTSFailed(str(e))
        except (ConnectionError, TimeoutError) as e:
            last_error = TTSFailed(str(e))

    raise TTSFailed("TTS failed after 4 attempts") from last_error
```

Also add to the imports block at the top of `briefcast/tools/elevenlabs.py`:
```python
from pathlib import Path  # already present if not — add it
from briefcast.errors import TTSFailed  # add alongside existing QuotaExceeded, TranscriptionFailed
from briefcast.models import Chapter
```

- [ ] **Step 4: Run tests to confirm they pass**

```bash
pytest tests/test_elevenlabs.py -x -q
```
Expected: all pass.

- [ ] **Step 5: Run full suite**

```bash
pytest -x -q
```
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add briefcast/tools/elevenlabs.py tests/test_elevenlabs.py
git commit -m "feat(phase3): add synthesise() to elevenlabs.py with retry and caching"
```

---

## Task 5: Implement ffmpeg.py (TDD)

**Files:**
- Create: `briefcast/tools/ffmpeg.py`
- Create: `tests/test_ffmpeg.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_ffmpeg.py`:

```python
"""Tests for briefcast/tools/ffmpeg.py — audio assembly.

All tests mock subprocess.run; no real ffmpeg calls are made.
"""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from briefcast.errors import AssembleFailed

PATCH_SUBPROCESS = "briefcast.tools.ffmpeg.subprocess.run"


def _fake_success(returncode: int = 0) -> MagicMock:
    result = MagicMock()
    result.returncode = returncode
    result.stderr = ""
    return result


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_assemble_returns_output_path(tmp_path):
    """assemble() returns the output_path it was given."""
    from briefcast.tools.ffmpeg import assemble

    chapter_paths = [tmp_path / "ch_0.mp3"]
    output_path = tmp_path / "output.m4a"

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()):
        result = assemble(chapter_paths, output_path)

    assert result == output_path


def test_assemble_calls_ffmpeg_subprocess(tmp_path):
    """assemble() invokes ffmpeg via subprocess.run."""
    from briefcast.tools.ffmpeg import assemble

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")

    mock_run.assert_called_once()
    cmd = mock_run.call_args.args[0]
    assert cmd[0] == "ffmpeg"


def test_assemble_passes_input_file_to_ffmpeg(tmp_path):
    """Each chapter path is passed as a -i flag to ffmpeg."""
    from briefcast.tools.ffmpeg import assemble

    ch0 = tmp_path / "ch_0.mp3"
    ch1 = tmp_path / "ch_1.mp3"

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble([ch0, ch1], tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    assert "-i" in cmd
    assert str(ch0) in cmd
    assert str(ch1) in cmd


def test_assemble_output_path_in_ffmpeg_command(tmp_path):
    """The output path appears as the last argument in the ffmpeg command."""
    from briefcast.tools.ffmpeg import assemble

    output_path = tmp_path / "output.m4a"

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble([tmp_path / "ch_0.mp3"], output_path)

    cmd = mock_run.call_args.args[0]
    assert cmd[-1] == str(output_path)


def test_assemble_encodes_aac_lc_128k(tmp_path):
    """ffmpeg command must specify AAC codec at 128 kbps."""
    from briefcast.tools.ffmpeg import assemble

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    assert "-c:a" in cmd
    idx = cmd.index("-c:a")
    assert cmd[idx + 1] == "aac"
    assert "-b:a" in cmd
    idx = cmd.index("-b:a")
    assert cmd[idx + 1] == "128k"


def test_assemble_sets_sample_rate_44100(tmp_path):
    """ffmpeg command must set sample rate to 44100 Hz."""
    from briefcast.tools.ffmpeg import assemble

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    assert "-ar" in cmd
    idx = cmd.index("-ar")
    assert cmd[idx + 1] == "44100"


def test_assemble_applies_loudnorm_filter(tmp_path):
    """filter_complex must include loudnorm=I=-16 to normalise output loudness."""
    from briefcast.tools.ffmpeg import assemble

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    filter_str = " ".join(cmd)
    assert "loudnorm" in filter_str
    assert "I=-16" in filter_str


def test_assemble_multi_chapter_includes_silence(tmp_path):
    """With multiple chapters, the filter_complex references silence (anullsrc)."""
    from briefcast.tools.ffmpeg import assemble

    ch_paths = [tmp_path / f"ch_{i}.mp3" for i in range(3)]

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble(ch_paths, tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    filter_str = " ".join(cmd)
    assert "anullsrc" in filter_str


def test_assemble_single_chapter_no_silence(tmp_path):
    """With a single chapter, no silence padding is needed."""
    from briefcast.tools.ffmpeg import assemble

    with patch(PATCH_SUBPROCESS, return_value=_fake_success()) as mock_run:
        assemble([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")

    cmd = mock_run.call_args.args[0]
    filter_str = " ".join(cmd)
    assert "anullsrc" not in filter_str


# ---------------------------------------------------------------------------
# Error handling
# ---------------------------------------------------------------------------


def test_assemble_raises_assemble_failed_on_nonzero_exit(tmp_path):
    """Any non-zero ffmpeg exit code raises AssembleFailed (non-retryable)."""
    from briefcast.tools.ffmpeg import assemble

    failed = MagicMock()
    failed.returncode = 1
    failed.stderr = "Invalid option: -bad"

    with patch(PATCH_SUBPROCESS, return_value=failed):
        with pytest.raises(AssembleFailed, match="ffmpeg exited 1"):
            assemble([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")


def test_assemble_error_message_includes_stderr(tmp_path):
    """AssembleFailed message includes ffmpeg stderr for diagnosis."""
    from briefcast.tools.ffmpeg import assemble

    failed = MagicMock()
    failed.returncode = 2
    failed.stderr = "No such filter: badfilter"

    with patch(PATCH_SUBPROCESS, return_value=failed):
        with pytest.raises(AssembleFailed, match="badfilter"):
            assemble([tmp_path / "ch_0.mp3"], tmp_path / "output.m4a")
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
pytest tests/test_ffmpeg.py -x -q
```
Expected: FAIL — `ModuleNotFoundError: No module named 'briefcast.tools.ffmpeg'`.

- [ ] **Step 3: Create ffmpeg.py**

Create `briefcast/tools/ffmpeg.py`:

```python
import subprocess
from pathlib import Path

from briefcast.errors import AssembleFailed


def assemble(audio_paths: list[Path], output_path: Path) -> Path:
    """Concatenate chapter MP3s into a single .m4a highlight reel.

    Inserts 1.5s of silence between chapters, normalises to -16 LUFS,
    encodes as AAC-LC 128 kbps 44.1 kHz.
    """
    n = len(audio_paths)
    filter_complex = _build_filter(n)

    input_flags: list[str] = []
    for p in audio_paths:
        input_flags += ["-i", str(p)]

    cmd = [
        "ffmpeg", "-y",
        *input_flags,
        "-filter_complex", filter_complex,
        "-map", "[out]",
        "-c:a", "aac",
        "-b:a", "128k",
        "-ar", "44100",
        str(output_path),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise AssembleFailed(
            f"ffmpeg exited {result.returncode}: {result.stderr[-500:]}"
        )

    return output_path


def _build_filter(n: int) -> str:
    """Build a filter_complex string for N chapter inputs.

    Single chapter: apply loudnorm directly.
    Multiple chapters: interleave 1.5s silence between each, concat, then loudnorm.
    """
    if n == 1:
        return "[0:a]loudnorm=I=-16:TP=-1.5:LRA=11[out]"

    parts: list[str] = []
    for i in range(n - 1):
        parts.append(
            f"anullsrc=r=44100:cl=stereo,atrim=duration=1.5,asetpts=PTS-STARTPTS[sil{i}]"
        )

    concat_inputs = "".join(
        f"[{i}:a][sil{i}]" if i < n - 1 else f"[{i}:a]"
        for i in range(n)
    )
    n_segments = 2 * n - 1
    parts.append(f"{concat_inputs}concat=n={n_segments}:v=0:a=1[acat]")
    parts.append("[acat]loudnorm=I=-16:TP=-1.5:LRA=11[out]")

    return ";".join(parts)
```

- [ ] **Step 4: Run tests to confirm they pass**

```bash
pytest tests/test_ffmpeg.py -x -q
```
Expected: all pass.

- [ ] **Step 5: Run full suite**

```bash
pytest -x -q
```
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add briefcast/tools/ffmpeg.py tests/test_ffmpeg.py
git commit -m "feat(phase3): add ffmpeg.py assemble() with concat, loudnorm, AAC-LC"
```

---

## Task 6: Wire main.py and update test_main.py

**Files:**
- Modify: `main.py`
- Modify: `tests/test_main.py`

- [ ] **Step 1: Write the failing tests**

Replace the entire contents of `tests/test_main.py`:

```python
"""Tests for main.py — Phase 3 pipeline wiring.

Strategy: run main.py via runpy.run_path so the __main__ guard fires naturally.
All external calls are patched. Chapter printing is gone — output is now audio.
"""

import hashlib
import runpy
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from briefcast.errors import AssembleFailed, LLMFailed, NoHighlightsFound, TTSFailed
from briefcast.models import Chapter

_MAIN = str(Path(__file__).parent.parent / "main.py")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_chapter(
    title="Use the 5-minute rule",
    script="Commit to just five minutes of a task to beat procrastination.",
    quotes=("just commit to five minutes",),
    reasoning="Concrete named technique.",
) -> Chapter:
    return Chapter(title=title, script=script, quotes=list(quotes), reasoning=reasoning)


def _run_main(
    argv,
    mock_download=None,
    mock_transcribe=None,
    mock_extract=None,
    mock_synthesise=None,
    mock_assemble=None,
):
    """Execute main.py under __main__ with all external dependencies patched.

    Returns (stdout_lines, exit_code) where exit_code is None for a clean exit.
    """
    transcript_stub = {"text": "some transcript text", "language_code": "en", "words": []}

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
        patch("briefcast.tools.elevenlabs.synthesise", sy),
        patch("briefcast.tools.ffmpeg.assemble", asm),
        patch("builtins.print", fake_print),
        patch("pathlib.Path.mkdir"),  # prevent real tmp/ dir creation in tests
    ):
        try:
            runpy.run_path(_MAIN, run_name="__main__")
        except SystemExit as exc:
            return captured, exc.code

    return captured, None


# ---------------------------------------------------------------------------
# url_hash derivation — pure, no I/O
# ---------------------------------------------------------------------------


def test_url_hash_is_sha256_first_16_chars():
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    expected = hashlib.sha256(url.encode()).hexdigest()[:16]
    assert len(expected) == 16
    assert hashlib.sha256(url.encode()).hexdigest()[:16] == expected


def test_url_hash_length_is_always_16():
    for url in [
        "https://youtu.be/abc",
        "https://www.youtube.com/watch?v=xyz&t=42",
        "x",
    ]:
        h = hashlib.sha256(url.encode()).hexdigest()[:16]
        assert len(h) == 16


def test_url_hash_is_hex_digits_only():
    url = "https://www.youtube.com/watch?v=test"
    h = hashlib.sha256(url.encode()).hexdigest()[:16]
    assert all(c in "0123456789abcdef" for c in h)


def test_url_hash_differs_for_different_urls():
    h1 = hashlib.sha256(b"https://youtu.be/aaa").hexdigest()[:16]
    h2 = hashlib.sha256(b"https://youtu.be/bbb").hexdigest()[:16]
    assert h1 != h2


# ---------------------------------------------------------------------------
# Missing URL argument → usage + exit 1
# ---------------------------------------------------------------------------


def test_no_args_prints_usage():
    lines, _ = _run_main(argv=[])
    assert any("Usage" in line for line in lines)


def test_no_args_exits_1():
    _, code = _run_main(argv=[])
    assert code == 1


# ---------------------------------------------------------------------------
# NoHighlightsFound → message + exit 0
# ---------------------------------------------------------------------------


def test_no_highlights_found_prints_reason():
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(side_effect=NoHighlightsFound("transcript too generic")),
    )
    assert any("No highlights found: transcript too generic" in l for l in lines)


def test_no_highlights_found_exits_0():
    _, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(side_effect=NoHighlightsFound("too generic")),
    )
    assert code == 0


# ---------------------------------------------------------------------------
# LLMFailed → message + exit 1
# ---------------------------------------------------------------------------


def test_llm_failed_prints_reason():
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(side_effect=LLMFailed("upstream 503")),
    )
    assert any("Extraction failed: upstream 503" in l for l in lines)


def test_llm_failed_exits_1():
    _, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract=MagicMock(side_effect=LLMFailed("rate limit")),
    )
    assert code == 1


# ---------------------------------------------------------------------------
# TTSFailed → message + exit 1
# ---------------------------------------------------------------------------


def test_tts_failed_prints_reason():
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_synthesise=MagicMock(side_effect=TTSFailed("ElevenLabs 500")),
    )
    assert any("TTS failed: ElevenLabs 500" in l for l in lines)


def test_tts_failed_exits_1():
    _, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_synthesise=MagicMock(side_effect=TTSFailed("transient error")),
    )
    assert code == 1


# ---------------------------------------------------------------------------
# AssembleFailed → message + exit 1
# ---------------------------------------------------------------------------


def test_assemble_failed_prints_reason():
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_assemble=MagicMock(side_effect=AssembleFailed("ffmpeg exited 1: bad codec")),
    )
    assert any("Assembly failed: ffmpeg exited 1: bad codec" in l for l in lines)


def test_assemble_failed_exits_1():
    _, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_assemble=MagicMock(side_effect=AssembleFailed("codec error")),
    )
    assert code == 1


# ---------------------------------------------------------------------------
# Successful run → prints output path + exits 0
# ---------------------------------------------------------------------------


def test_successful_run_prints_done_with_output_path():
    output = Path("/tmp/output.m4a")
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_assemble=MagicMock(return_value=output),
    )
    assert any(str(output) in line for line in lines)


def test_successful_run_exits_0():
    _, code = _run_main(argv=["https://youtu.be/abc"])
    assert code is None or code == 0
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
pytest tests/test_main.py -x -q
```
Expected: FAIL — patch targets for `synthesise`/`assemble` not found, or chapter-print assertions fail.

- [ ] **Step 3: Update main.py**

Replace the entire contents of `main.py`:

```python
import hashlib
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # load .env before any SDK imports read env vars

from briefcast.errors import AssembleFailed, LLMFailed, NoHighlightsFound, TTSFailed
from briefcast.tools.elevenlabs import synthesise, transcribe
from briefcast.tools.extractor import extract
from briefcast.tools.ffmpeg import assemble
from briefcast.tools.youtube import download_audio

# DEV ONLY — remove before v1
DEV_TRIM = True

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python main.py <youtube-url>")
        sys.exit(1)

    if DEV_TRIM:
        print("[DEV] Trimming to 120s — remove DEV_TRIM before v1")

    url = sys.argv[1]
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
    print(f"Done — language: {transcript.get('language_code')}, words: {word_count}")

    print("Extracting highlights...")
    try:
        chapters = extract(transcript["text"], work_dir / "chapters.json")
    except NoHighlightsFound as exc:
        print(f"No highlights found: {exc}")
        sys.exit(0)
    except LLMFailed as exc:
        print(f"Extraction failed: {exc}")
        sys.exit(1)

    print(f"Synthesising {len(chapters)} chapter(s)...")
    try:
        chapter_paths = synthesise(chapters, work_dir)
    except TTSFailed as exc:
        print(f"TTS failed: {exc}")
        sys.exit(1)

    print("Assembling audio...")
    try:
        output_path = assemble(chapter_paths, work_dir / "output.m4a")
    except AssembleFailed as exc:
        print(f"Assembly failed: {exc}")
        sys.exit(1)

    print(f"Done: {output_path}")
```

- [ ] **Step 4: Run tests to confirm they pass**

```bash
pytest tests/test_main.py -x -q
```
Expected: all pass.

- [ ] **Step 5: Run full suite**

```bash
pytest -x -q
```
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
git add main.py tests/test_main.py
git commit -m "feat(phase3): wire full audio pipeline in main.py"
```

---

## Self-check after all tasks

Run once everything is done:

```bash
pytest -v
```

Expected: all tests pass, no skips, no warnings about missing imports.

Verify imports are clean:

```bash
python -c "
from briefcast.tools.elevenlabs import transcribe, synthesise
from briefcast.tools.ffmpeg import assemble
from briefcast.tools.youtube import download_audio
from briefcast.tools.extractor import extract
from briefcast.errors import TTSFailed, AssembleFailed
print('all imports ok')
"
```
Expected: `all imports ok`
