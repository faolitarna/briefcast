import re
import subprocess
from pathlib import Path

import yt_dlp

from briefcast.errors import DownloadFailed, InvalidURL
from briefcast.tools.retry import retry_call

_YOUTUBE_RE = re.compile(
    r"^https?://(www\.)?(youtube\.com|youtu\.be|m\.youtube\.com)/"
)


def _fmt_bytes(n: float) -> str:
    for unit in ("B", "KiB", "MiB", "GiB"):
        if n < 1024:
            return f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}TiB"


def _progress_hook(d: dict) -> None:
    if d["status"] == "downloading":
        downloaded = d.get("downloaded_bytes") or 0
        total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
        speed = d.get("speed") or 0
        eta = d.get("eta")

        pct = f"{100 * downloaded / total:.1f}%" if total else "?%"
        spd = f"{_fmt_bytes(speed)}/s" if speed else "?/s"
        eta_str = f"{int(eta)}s" if eta is not None else "?s"
        print(f"\r[DL] {pct}  {spd}  ETA {eta_str}   ", end="", flush=True)
    elif d["status"] == "finished":
        print()


def _validate_url(url: str) -> None:
    if not _YOUTUBE_RE.match(url):
        raise InvalidURL(f"Not a YouTube URL: {url}")


def _trim_local(src: Path, duration_s: int) -> Path:
    """Trim audio to duration_s using ffmpeg stream-copy (no re-encoding). Cached by filename suffix."""
    dest = src.with_stem(src.stem + f".trim{duration_s}")
    if dest.exists():
        return dest
    subprocess.run(
        ["ffmpeg", "-i", str(src), "-t", str(duration_s), "-c", "copy", str(dest), "-y"],
        check=True,
        capture_output=True,
    )
    return dest


def download_audio(url: str, work_dir: Path, trim_seconds: int | None = None) -> Path:
    """Download audio from a YouTube URL, returning path to the audio file.

    Caches by video title — skips download on re-run. Retries on transient yt-dlp errors.
    """
    _validate_url(url)
    work_dir.mkdir(parents=True, exist_ok=True)

    ydl_opts = {
        "format": "bestaudio[ext=webm]/bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": str(work_dir / "%(title)s.%(ext)s"),
        "noprogress": True,           # suppress yt-dlp's built-in progress bar
        "progress_hooks": [_progress_hook],  # our own single-line progress
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        if info is None:
            raise DownloadFailed(f"Could not retrieve video info for: {url}")

        title = info.get("title") or ""
        cached = _find_cached(work_dir, title)
        if not cached:
            def _do_download():
                try:
                    return ydl.extract_info(url, download=True)
                except yt_dlp.utils.DownloadError as e:
                    raise DownloadFailed(str(e)) from e

            def _on_retry(attempt: int, wait: int, error: Exception) -> None:
                print(f"[DL] retrying in {wait}s (attempt {attempt})...")

            info = retry_call(_do_download, (DownloadFailed,), on_retry=_on_retry)
            if info is None:
                raise DownloadFailed(f"Download failed for: {url}")
            cached = Path(ydl.prepare_filename(info))

    if trim_seconds is not None:
        return _trim_local(cached, trim_seconds)

    return cached


def _find_cached(work_dir: Path, title: str) -> Path | None:
    for p in work_dir.iterdir():
        if p.stem == title:
            return p
    return None
