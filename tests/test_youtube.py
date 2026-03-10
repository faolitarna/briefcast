"""Tests for briefcast/tools/youtube.py.

Design principles used here:
- One behaviour per test — if a test fails you know exactly what broke.
- Test names are sentences: test_<what happens>_when_<condition>.
- No real network calls — yt_dlp.YoutubeDL is always mocked.
- pytest.mark.parametrize for pure functions (avoids copy-paste).
- tmp_path fixture (built into pytest) for throwaway directories.
"""

import os
import pytest
from unittest.mock import patch

from briefcast.tools.youtube import download_audio, _find_cached


# ---------------------------------------------------------------------------
# _find_cached — pure filesystem lookup, no network
# ---------------------------------------------------------------------------
# Why test this separately from download_audio?
# It's the function that replaced the buggy glob_escape + glob approach.
# Testing it in isolation lets us verify it handles special characters
# correctly — the exact scenario that was broken before.
#
# We use tmp_path (real filesystem) instead of mocking os.listdir because
# the function is simple enough that a real directory is clearer and safer.
# ---------------------------------------------------------------------------

def test_find_cached_returns_path_when_file_exists(tmp_path):
    """When a file with the matching title stem exists, return its full path."""
    (tmp_path / "My Video.webm").touch()

    result = _find_cached(str(tmp_path), "My Video")

    assert result == str(tmp_path / "My Video.webm")


def test_find_cached_returns_none_when_no_match(tmp_path):
    """When no file matches the title, return None."""
    (tmp_path / "Other Video.webm").touch()

    result = _find_cached(str(tmp_path), "My Video")

    assert result is None


def test_find_cached_returns_none_for_empty_dir(tmp_path):
    """An empty directory has no matches — should not crash."""
    result = _find_cached(str(tmp_path), "My Video")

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
    Now we use os.listdir + splitext — no escaping needed.
    """
    (tmp_path / f"{title}.m4a").touch()

    result = _find_cached(str(tmp_path), title)

    assert result == str(tmp_path / f"{title}.m4a")


def test_find_cached_ignores_partial_stem_match(tmp_path):
    """A file whose stem is a substring of the title must not match.

    e.g. "My Video Extended.webm" should not match title "My Video".
    """
    (tmp_path / "My Video Extended.webm").touch()

    result = _find_cached(str(tmp_path), "My Video")

    assert result is None


# ---------------------------------------------------------------------------
# download_audio — side-effectful, wraps yt_dlp
# ---------------------------------------------------------------------------
# Strategy: patch yt_dlp.YoutubeDL at the point it is *used* (inside the
# youtube module), not at the point it is *defined* (in yt_dlp).
#
# The patch target "briefcast.tools.youtube.yt_dlp.YoutubeDL" intercepts
# every `with yt_dlp.YoutubeDL(opts) as ydl:` call in the module under test.
#
# The function calls YoutubeDL twice:
#   1st call — metadata fetch (download=False)
#   2nd call — actual download (download=True)
#
# We use side_effect=[ctx1, ctx2] to return a different mock for each call.
# ---------------------------------------------------------------------------

PATCH_TARGET = "briefcast.tools.youtube.yt_dlp.YoutubeDL"
FAKE_URL = "https://www.youtube.com/watch?v=fake"


def test_returns_cached_file_without_downloading(tmp_path, make_ydl_context):
    """If a file with the video title already exists, return it immediately.

    The second YoutubeDL context (the downloader) must never be opened,
    because we should not hit the network when a cache hit exists.
    """
    # Arrange: metadata fetch returns a known title.
    meta_ctx = make_ydl_context(title="My Video")

    # Place a fake cached file that matches the title.
    cached_file = tmp_path / "My Video.webm"
    cached_file.touch()

    with patch(PATCH_TARGET, side_effect=[meta_ctx]) as mock_ydl_cls:
        result = download_audio(FAKE_URL, output_dir=str(tmp_path))

    assert result == str(cached_file)
    # YoutubeDL was instantiated exactly once (metadata only).
    assert mock_ydl_cls.call_count == 1


def test_downloads_when_cache_miss(tmp_path, make_ydl_context):
    """When no cached file exists, perform the download and return the path
    reported by prepare_filename.
    """
    # Arrange: two separate contexts for the two with-blocks.
    expected_path = str(tmp_path / "My Video.webm")
    meta_ctx = make_ydl_context(title="My Video")
    download_ctx = make_ydl_context(title="My Video", filename=expected_path)

    with patch(PATCH_TARGET, side_effect=[meta_ctx, download_ctx]):
        result = download_audio(FAKE_URL, output_dir=str(tmp_path))

    assert result == expected_path


def test_raises_value_error_when_metadata_returns_none(tmp_path, make_ydl_context):
    """If extract_info returns None during the metadata fetch, raise ValueError.

    This guards against yt_dlp returning None for invalid or private videos.
    """
    meta_ctx = make_ydl_context()
    # Override the default return value to simulate failure.
    meta_ctx.extract_info.return_value = None

    with patch(PATCH_TARGET, side_effect=[meta_ctx]):
        with pytest.raises(ValueError, match="Could not retrieve video info"):
            download_audio(FAKE_URL, output_dir=str(tmp_path))


def test_raises_value_error_when_download_returns_none(tmp_path, make_ydl_context):
    """If extract_info returns None during the actual download, raise ValueError.

    A cache miss triggers the download path — we still need to guard
    against a None result at that stage.
    """
    meta_ctx = make_ydl_context(title="My Video")  # cache miss — no file created
    download_ctx = make_ydl_context(title="My Video")
    download_ctx.extract_info.return_value = None  # download step fails

    with patch(PATCH_TARGET, side_effect=[meta_ctx, download_ctx]):
        with pytest.raises(ValueError, match="Download failed"):
            download_audio(FAKE_URL, output_dir=str(tmp_path))


def test_creates_output_dir_if_missing(tmp_path, make_ydl_context):
    """output_dir is created if it does not exist.

    This prevents callers from having to manually mkdir before calling.
    """
    new_dir = str(tmp_path / "deep" / "subdir")
    assert not os.path.exists(new_dir)

    expected_path = os.path.join(new_dir, "My Video.webm")
    meta_ctx = make_ydl_context(title="My Video")
    download_ctx = make_ydl_context(title="My Video", filename=expected_path)

    with patch(PATCH_TARGET, side_effect=[meta_ctx, download_ctx]):
        download_audio(FAKE_URL, output_dir=new_dir)

    assert os.path.isdir(new_dir)


def test_dev_trim_adds_range_and_keyframe_options(tmp_path, make_ydl_context):
    """When dev_trim=True, the ydl_opts passed to YoutubeDL must include
    download_ranges (callable) and force_keyframes_at_cuts=True.

    Why test the options dict?
    We can't observe yt_dlp's internal behaviour, but we can assert that we
    are asking it to do the right thing via the options we pass.
    """
    expected_path = str(tmp_path / "My Video.webm")
    meta_ctx = make_ydl_context(title="My Video")
    download_ctx = make_ydl_context(title="My Video", filename=expected_path)

    captured_opts: list[dict] = []

    # Wrap the side_effect so we can intercept the constructor arguments.
    original_side_effect = [meta_ctx, download_ctx]

    def capturing_constructor(opts):
        captured_opts.append(opts)
        return original_side_effect.pop(0)

    with patch(PATCH_TARGET, side_effect=capturing_constructor):
        download_audio(FAKE_URL, output_dir=str(tmp_path), dev_trim=True)

    # Both calls receive the same opts dict; check the first one (metadata fetch).
    opts = captured_opts[0]
    assert "download_ranges" in opts, "dev_trim must set download_ranges"
    assert callable(opts["download_ranges"]), "download_ranges must be a callable"
    assert opts["force_keyframes_at_cuts"] is True


def test_dev_trim_not_set_by_default(tmp_path, make_ydl_context):
    """Without dev_trim, the trim options must be absent from ydl_opts.

    This ensures dev-only behaviour doesn't accidentally leak into production.
    """
    expected_path = str(tmp_path / "My Video.webm")
    meta_ctx = make_ydl_context(title="My Video")
    download_ctx = make_ydl_context(title="My Video", filename=expected_path)

    captured_opts: list[dict] = []

    def capturing_constructor(opts):
        captured_opts.append(opts)
        return [meta_ctx, download_ctx].pop(0)

    with patch(PATCH_TARGET, side_effect=capturing_constructor):
        download_audio(FAKE_URL, output_dir=str(tmp_path))  # dev_trim defaults to False

    opts = captured_opts[0]
    assert "download_ranges" not in opts
    assert "force_keyframes_at_cuts" not in opts
