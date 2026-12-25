"""Tests for briefcast/tools/youtube.py.

Design principles used here:
- One behaviour per test — if a test fails you know exactly what broke.
- Test names are sentences: test_<what happens>_when_<condition>.
- No real network calls — yt_dlp.YoutubeDL is always mocked.
- pytest.mark.parametrize for pure functions (avoids copy-paste).
- tmp_path fixture (built into pytest) for throwaway directories.
"""

import subprocess
from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from briefcast.errors import DownloadFailed, InvalidURL, TrimFailed
from briefcast.tools.youtube import _find_cached, download_audio

# ---------------------------------------------------------------------------
# _find_cached — pure filesystem lookup, no network
# ---------------------------------------------------------------------------


def test_find_cached_returns_path_when_file_exists(tmp_path: Path) -> None:
    """When a file with the matching title stem exists, return its full path."""
    (tmp_path / "My Video.webm").touch()

    result = _find_cached(tmp_path, "My Video")

    assert result == tmp_path / "My Video.webm"


def test_find_cached_returns_none_when_no_match(tmp_path: Path) -> None:
    """When no file matches the title, return None."""
    (tmp_path / "Other Video.webm").touch()

    result = _find_cached(tmp_path, "My Video")

    assert result is None


def test_find_cached_returns_none_for_empty_dir(tmp_path: Path) -> None:
    """An empty directory has no matches — should not crash."""
    result = _find_cached(tmp_path, "My Video")

    assert result is None


@pytest.mark.parametrize(
    "title",
    [
        "My Podcast [HD]",
        "What*Ever",
        "Question?Mark",
        "All [Special]*Chars?Here",
    ],
)
def test_find_cached_handles_special_characters(tmp_path: Path, title: str) -> None:
    """Titles with glob-special characters ([ ] * ?) must match exactly.

    This is the scenario that was broken with the old glob_escape approach.
    Now we use Path.iterdir() + stem comparison — no escaping needed.
    """
    (tmp_path / f"{title}.m4a").touch()

    result = _find_cached(tmp_path, title)

    assert result == tmp_path / f"{title}.m4a"


def test_find_cached_ignores_partial_stem_match(tmp_path: Path) -> None:
    """A file whose stem is a substring of the title must not match."""
    (tmp_path / "My Video Extended.webm").touch()

    result = _find_cached(tmp_path, "My Video")

    assert result is None


# ---------------------------------------------------------------------------
# download_audio — side-effectful, wraps yt_dlp
# ---------------------------------------------------------------------------

PATCH_TARGET = "briefcast.tools.youtube.yt_dlp.YoutubeDL"
FAKE_URL = "https://www.youtube.com/watch?v=fake"


# --- URL Validation ---


@pytest.mark.parametrize(
    "url",
    [
        "https://www.vimeo.com/12345",
        "https://example.com/video",
        "not-a-url",
        "",
    ],
)
def test_raises_invalid_url_for_non_youtube_domains(tmp_path: Path, url: str) -> None:
    with pytest.raises(InvalidURL):
        download_audio(url, work_dir=tmp_path)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=abc123",
        "https://youtube.com/watch?v=abc123",
        "https://youtu.be/abc123",
        "https://m.youtube.com/watch?v=abc123",
        "https://www.youtube.com/shorts/abc123",
    ],
)
def test_accepts_valid_youtube_urls(tmp_path: Path, make_ydl_context: Callable[..., MagicMock], url: str) -> None:
    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]

    with patch(PATCH_TARGET, return_value=ctx):
        result = download_audio(url, work_dir=tmp_path)

    assert result.audio_path == expected_path


# --- DownloadFailed errors ---


def test_raises_download_failed_when_metadata_returns_none(
    tmp_path: Path, make_ydl_context: Callable[..., MagicMock]
) -> None:
    ctx = make_ydl_context()
    ctx.extract_info.return_value = None

    with patch(PATCH_TARGET, return_value=ctx):
        with pytest.raises(DownloadFailed, match="Could not retrieve video info"):
            download_audio(FAKE_URL, work_dir=tmp_path)


def test_raises_download_failed_when_download_returns_none(
    tmp_path: Path, make_ydl_context: Callable[..., MagicMock]
) -> None:
    ctx = make_ydl_context(title="My Video")
    ctx.extract_info.side_effect = [{"title": "My Video"}, None]

    with patch(PATCH_TARGET, return_value=ctx):
        with pytest.raises(DownloadFailed, match="Download failed"):
            download_audio(FAKE_URL, work_dir=tmp_path)


# --- Cache / download happy paths ---


def test_returns_cached_file_without_downloading(tmp_path: Path, make_ydl_context: Callable[..., MagicMock]) -> None:
    """If a file with the video title already exists, return it immediately.

    extract_info is only called once (metadata) — the cache hit causes an
    early return before the download call.
    """
    ctx = make_ydl_context(title="My Video")
    cached_file = tmp_path / "My Video.webm"
    cached_file.touch()

    with patch(PATCH_TARGET, return_value=ctx):
        result = download_audio(FAKE_URL, work_dir=tmp_path)

    assert result.audio_path == cached_file
    assert result.saved
    ctx.extract_info.assert_called_once()


def test_downloads_when_cache_miss(tmp_path: Path, make_ydl_context: Callable[..., MagicMock]) -> None:
    """When no cached file exists, perform the download and return the path
    reported by prepare_filename.
    """
    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]

    with patch(PATCH_TARGET, return_value=ctx):
        result = download_audio(FAKE_URL, work_dir=tmp_path)

    assert result.audio_path == expected_path


def test_creates_work_dir_if_missing(tmp_path: Path, make_ydl_context: Callable[..., MagicMock]) -> None:
    """work_dir is created if it does not exist."""
    new_dir = tmp_path / "deep" / "subdir"
    assert not new_dir.exists()

    expected_path = new_dir / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]

    with patch(PATCH_TARGET, return_value=ctx):
        download_audio(FAKE_URL, work_dir=new_dir)

    assert new_dir.is_dir()


# --- Retry ---


def test_download_retries_on_failure_and_succeeds(tmp_path: Path, make_ydl_context: Callable[..., MagicMock]) -> None:
    """yt-dlp fails twice, succeeds on third attempt."""
    import yt_dlp

    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))

    # Metadata call succeeds, then download fails twice, then succeeds
    ctx.extract_info.side_effect = [
        {"title": "My Video"},  # metadata
        yt_dlp.utils.DownloadError("timeout"),  # download attempt 1
        yt_dlp.utils.DownloadError("timeout"),  # download attempt 2
        {"title": "My Video"},  # download attempt 3
    ]

    with (
        patch(PATCH_TARGET, return_value=ctx),
        patch("briefcast.retry.time.sleep"),
    ):
        result = download_audio(FAKE_URL, work_dir=tmp_path)

    assert result.audio_path == expected_path


def test_metadata_lookup_retries_on_failure_and_succeeds(
    tmp_path: Path, make_ydl_context: Callable[..., MagicMock]
) -> None:
    """The lookup before the download needs the network too, so it gets the same retries."""
    import yt_dlp

    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [
        yt_dlp.utils.DownloadError("connection refused"),  # metadata attempt 1
        {"title": "My Video"},  # metadata attempt 2
        {"title": "My Video"},  # download
    ]

    with (
        patch(PATCH_TARGET, return_value=ctx),
        patch("briefcast.retry.time.sleep"),
    ):
        result = download_audio(FAKE_URL, work_dir=tmp_path)

    assert result.audio_path == expected_path


def test_raises_download_failed_when_metadata_lookup_keeps_failing(
    tmp_path: Path, make_ydl_context: Callable[..., MagicMock]
) -> None:
    import yt_dlp

    ctx = make_ydl_context()
    ctx.extract_info.side_effect = yt_dlp.utils.DownloadError("connection refused")

    with (
        patch(PATCH_TARGET, return_value=ctx),
        patch("briefcast.retry.time.sleep"),
        pytest.raises(DownloadFailed, match="connection refused"),
    ):
        download_audio(FAKE_URL, work_dir=tmp_path)


# --- trim_seconds ---


def test_trim_seconds_trims_to_given_duration(tmp_path: Path, make_ydl_context: Callable[..., MagicMock]) -> None:
    """trim_seconds=90 calls trim_audio with 90."""
    from unittest.mock import patch as _patch

    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]
    trimmed_path = tmp_path / "My Video.trim90.webm"

    with (
        patch(PATCH_TARGET, return_value=ctx),
        _patch("briefcast.tools.youtube.trim_audio", return_value=trimmed_path) as mock_trim,
    ):
        result = download_audio(FAKE_URL, work_dir=tmp_path, trim_seconds=90)

    mock_trim.assert_called_once_with(expected_path, 90)
    assert result.audio_path == trimmed_path


def test_no_trim_by_default(tmp_path: Path, make_ydl_context: Callable[..., MagicMock]) -> None:
    """Without trim_seconds, trim_audio is never called."""
    from unittest.mock import patch as _patch

    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]

    with (
        patch(PATCH_TARGET, return_value=ctx),
        _patch("briefcast.tools.youtube.trim_audio") as mock_trim,
    ):
        download_audio(FAKE_URL, work_dir=tmp_path)

    mock_trim.assert_not_called()


# ---------------------------------------------------------------------------
# _make_progress_hook — pure function
# ---------------------------------------------------------------------------


def test_make_progress_hook_calls_on_progress_when_downloading() -> None:
    from briefcast.tools.youtube import _make_progress_hook

    calls = []
    hook = _make_progress_hook(lambda pct, spd, eta: calls.append((pct, spd, eta)))

    hook(
        {
            "status": "downloading",
            "downloaded_bytes": 500,
            "total_bytes": 1000,
            "speed": 1024 * 1024,
            "eta": 30,
        }
    )

    assert len(calls) == 1
    assert calls[0][0] == pytest.approx(50.0)
    assert "MiB/s" in calls[0][1]
    assert calls[0][2] == "30s"


def test_make_progress_hook_handles_unknown_total() -> None:
    from briefcast.tools.youtube import _make_progress_hook

    calls = []
    hook = _make_progress_hook(lambda pct, spd, eta: calls.append(pct))

    hook({"status": "downloading", "downloaded_bytes": 100, "total_bytes": 0, "speed": None, "eta": None})

    assert calls[0] == pytest.approx(0.0)


def test_make_progress_hook_does_nothing_without_callback() -> None:
    from briefcast.tools.youtube import _make_progress_hook

    hook = _make_progress_hook(None)
    hook({"status": "downloading", "downloaded_bytes": 100, "total_bytes": 1000})


def test_make_progress_hook_ignores_non_downloading_status() -> None:
    from briefcast.tools.youtube import _make_progress_hook

    calls = []
    hook = _make_progress_hook(lambda pct, spd, eta: calls.append(pct))

    hook({"status": "finished"})

    assert calls == []


def test_download_audio_accepts_on_progress_param(tmp_path: Path, make_ydl_context: Callable[..., MagicMock]) -> None:
    from briefcast.tools.youtube import download_audio

    expected_path = tmp_path / "My Video.webm"
    ctx = make_ydl_context(title="My Video", filename=str(expected_path))
    ctx.extract_info.side_effect = [{"title": "My Video"}, {"title": "My Video"}]

    with patch(PATCH_TARGET, return_value=ctx):
        result = download_audio(FAKE_URL, work_dir=tmp_path, on_progress=lambda p, s, e: None)

    assert result.audio_path == expected_path


def test_trim_timeout_fails_and_leaves_no_partial_file(
    tmp_path: Path, make_ydl_context: Callable[..., MagicMock]
) -> None:
    """The next run must not use a half-trimmed file as its cache."""
    (tmp_path / "My Video.webm").touch()
    trimmed_path = tmp_path / "My Video.trim90.webm"

    def stopped_ffmpeg(cmd: list[str], *, timeout: float, **_options: object) -> None:
        trimmed_path.write_bytes(b"partial")
        raise subprocess.TimeoutExpired(cmd, timeout)

    with (
        patch(PATCH_TARGET, return_value=make_ydl_context(title="My Video")),
        patch("briefcast.tools.ffmpeg.subprocess.run", side_effect=stopped_ffmpeg),
        pytest.raises(TrimFailed, match="timed out"),
    ):
        download_audio(FAKE_URL, work_dir=tmp_path, trim_seconds=90)

    assert not trimmed_path.exists()
