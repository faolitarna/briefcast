import logging
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yt_dlp

from briefcast.errors import DownloadFailed, InvalidURL
from briefcast.retry import retry_call

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_YOUTUBE_RE = re.compile(r"^https?://(www\.)?(youtube\.com|youtu\.be|m\.youtube\.com)/")
_AUDIO_FORMAT = "bestaudio[ext=webm]/bestaudio[ext=m4a]/bestaudio/best"

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


class _YtdlpLogger:
    """Routes yt-dlp output through Python logging instead of directly to stderr."""

    def debug(self, msg: str) -> None:
        logger.debug("%s", msg)

    def info(self, msg: str) -> None:
        # yt-dlp "info" is too chatty — demote to DEBUG
        logger.debug("%s", msg)

    def warning(self, msg: str) -> None:
        logger.warning("%s", msg)

    def error(self, msg: str) -> None:
        logger.error("%s", msg)


def _format_bytes(n: float) -> str:
    for unit in ("B", "KiB", "MiB", "GiB"):
        if n < 1024:
            return f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}TiB"


def _make_progress_hook(
    on_progress: Callable[[float, str, str], None] | None,
) -> Callable[[dict[str, Any]], None]:
    def hook(d: dict[str, Any]) -> None:
        if d["status"] != "downloading":
            return
        downloaded = d.get("downloaded_bytes") or 0
        total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
        speed = d.get("speed") or 0
        eta = d.get("eta")

        pct = 100.0 * downloaded / total if total else 0.0
        spd = f"{_format_bytes(speed)}/s" if speed else "?/s"
        eta_str = f"{int(eta)}s" if eta is not None else "?s"

        if on_progress:
            on_progress(pct, spd, eta_str)

    return hook


def _validate_url(url: str) -> None:
    if not _YOUTUBE_RE.match(url):
        raise InvalidURL(f"Not a YouTube URL: {url}")


def _find_cached(work_dir: Path, title: str) -> Path | None:
    for p in work_dir.iterdir():
        if p.stem == title:
            return p
    return None


def _trim_local(src: Path, duration_s: int) -> Path:
    """Trim audio to duration_s using ffmpeg stream-copy (no re-encoding). Cached by filename suffix."""
    dest = src.with_stem(src.stem + f".trim{duration_s}")
    if dest.exists():
        return dest
    # S603: safe, because no shell runs, so a video title in a path cannot act as a command.
    # S607: the install location of ffmpeg differs between computers, so PATH must find it.
    subprocess.run(  # noqa: S603
        ["ffmpeg", "-i", str(src), "-t", str(duration_s), "-c", "copy", str(dest), "-y"],  # noqa: S607
        check=True,
        capture_output=True,
    )
    return dest


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def download_audio(
    url: str,
    work_dir: Path,
    trim_seconds: int | None = None,
    on_progress: Callable[[float, str, str], None] | None = None,
) -> Path:
    """Download audio from a YouTube URL, returning path to the audio file.

    Caches by video title — skips download on re-run. Retries on transient yt-dlp errors.
    on_progress: optional callback(pct: float, speed: str, eta: str) for progress reporting.
    """
    _validate_url(url)
    work_dir.mkdir(parents=True, exist_ok=True)

    ydl_opts = {
        "format": _AUDIO_FORMAT,
        "outtmpl": str(work_dir / "%(title)s.%(ext)s"),
        "quiet": True,
        "noprogress": True,
        "logger": _YtdlpLogger(),
        "progress_hooks": [_make_progress_hook(on_progress)],
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        if info is None:
            raise DownloadFailed(f"Could not retrieve video info for: {url}")

        title = info.get("title") or ""
        cached = _find_cached(work_dir, title)
        if not cached:

            def _do_download() -> dict[str, Any] | None:
                try:
                    return ydl.extract_info(url, download=True)
                except yt_dlp.utils.DownloadError as e:
                    raise DownloadFailed(str(e)) from e

            info = retry_call(
                _do_download,
                (DownloadFailed,),
                on_retry=lambda attempt, wait, exc: logger.warning(
                    "download retrying in %ds (attempt %d): %s", wait, attempt, exc
                ),
            )
            if info is None:
                raise DownloadFailed(f"Download failed for: {url}")
            cached = Path(ydl.prepare_filename(info))

    if trim_seconds is not None:
        return _trim_local(cached, trim_seconds)

    return cached
