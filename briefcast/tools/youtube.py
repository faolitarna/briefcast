import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yt_dlp

from briefcast.errors import DownloadFailed, InvalidURL
from briefcast.models import DownloadResult
from briefcast.retry import retry_call
from briefcast.tools.ffmpeg import trim_audio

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
        # yt-dlp also raises the error, and briefcast shows that one.
        logger.debug("%s", msg)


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


def _extract_info(ydl: yt_dlp.YoutubeDL, url: str, *, download: bool) -> dict[str, Any] | None:
    """Look up the video, and also download it if download is true. Retries when yt-dlp fails."""

    def _attempt() -> dict[str, Any] | None:
        try:
            return ydl.extract_info(url, download=download)
        except yt_dlp.utils.DownloadError as e:
            raise DownloadFailed(str(e)) from e

    return retry_call(
        _attempt,
        (DownloadFailed,),
        on_retry=lambda attempt, wait, exc: logger.warning(
            "download retrying in %ds (attempt %d): %s", wait, attempt, exc
        ),
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def download_audio(
    url: str,
    work_dir: Path,
    trim_seconds: int | None = None,
    on_progress: Callable[[float, str, str], None] | None = None,
) -> DownloadResult:
    """Download audio from a YouTube URL.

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
        # The colour codes would go into the error messages.
        "color": "no_color",
        "logger": _YtdlpLogger(),
        "progress_hooks": [_make_progress_hook(on_progress)],
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = _extract_info(ydl, url, download=False)
        if info is None:
            raise DownloadFailed(f"Could not retrieve video info for: {url}")

        title = info.get("title") or ""
        audio_path = _find_cached(work_dir, title)
        saved = audio_path is not None
        if audio_path is None:
            info = _extract_info(ydl, url, download=True)
            if info is None:
                raise DownloadFailed(f"Download failed for: {url}")
            audio_path = Path(ydl.prepare_filename(info))

    if trim_seconds is not None:
        audio_path = trim_audio(audio_path, trim_seconds)

    return DownloadResult(audio_path, saved)
