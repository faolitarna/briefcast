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


def test_dev_trim_calls_trim_local_after_download(tmp_path, make_ydl_context):
    """dev_trim=True calls _trim_local on the downloaded file and returns its result."""
    from unittest.mock import patch as _patch
    from briefcast.tools.youtube import _DEV_TRIM_SECONDS

    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]
    trimmed_path = tmp_path / "My Video.trim450.webm"

    with (
        patch(PATCH_TARGET, return_value=ctx),
        _patch("briefcast.tools.youtube._trim_local", return_value=trimmed_path) as mock_trim,
    ):
        result = download_audio(FAKE_URL, work_dir=tmp_path, dev_trim=True)

    mock_trim.assert_called_once_with(expected_path, _DEV_TRIM_SECONDS)
    assert result == trimmed_path


def test_dev_trim_does_not_use_download_ranges(tmp_path, make_ydl_context):
    """dev_trim=True must NOT add download_ranges to ydl_opts — trimming is local."""
    from unittest.mock import patch as _patch

    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]

    captured_opts: list[dict] = []

    def capturing_constructor(opts):
        captured_opts.append(opts)
        return ctx

    with (
        patch(PATCH_TARGET, side_effect=capturing_constructor),
        _patch("briefcast.tools.youtube._trim_local", return_value=expected_path),
    ):
        download_audio(FAKE_URL, work_dir=tmp_path, dev_trim=True)

    assert "download_ranges" not in captured_opts[0]
    assert "force_keyframes_at_cuts" not in captured_opts[0]


def test_dev_trim_not_set_by_default(tmp_path, make_ydl_context):
    """Without dev_trim, _trim_local is never called."""
    from unittest.mock import patch as _patch

    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]

    with (
        patch(PATCH_TARGET, return_value=ctx),
        _patch("briefcast.tools.youtube._trim_local") as mock_trim,
    ):
        download_audio(FAKE_URL, work_dir=tmp_path)

    mock_trim.assert_not_called()
