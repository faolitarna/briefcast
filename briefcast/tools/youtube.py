import subprocess
from pathlib import Path

import yt_dlp

_DEV_TRIM_SECONDS = 450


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
        print()  # newline after the progress line


def _trim_local(src: Path, duration_s: int) -> Path:
    """Trim audio file to duration_s seconds via local ffmpeg stream copy (fast)."""
    dest = src.with_stem(src.stem + f".trim{duration_s}")
    if dest.exists():
        return dest
    subprocess.run(
        ["ffmpeg", "-i", str(src), "-t", str(duration_s), "-c", "copy", str(dest), "-y"],
        check=True,
        capture_output=True,
    )
    return dest


def download_audio(url: str, work_dir: Path, dev_trim: bool = False) -> Path:
    """Download audio from a YouTube URL into work_dir. Returns the output file path.

    Caches to work_dir — skips download if the file already exists.
    If dev_trim=True, trims to _DEV_TRIM_SECONDS after download using local ffmpeg
    stream copy (much faster than yt-dlp's streaming download_ranges approach).
    """
    work_dir.mkdir(parents=True, exist_ok=True)

    ydl_opts = {
        "format": "bestaudio[ext=webm]/bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": str(work_dir / "%(title)s.%(ext)s"),
        "noprogress": True,  # suppress yt-dlp's own bar; our hook handles display
        "progress_hooks": [_progress_hook],
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:  # type: ignore[arg-type]
        info = ydl.extract_info(url, download=False)
        if info is None:
            raise ValueError(f"Could not retrieve video info for: {url}")

        title = info.get("title") or ""
        cached = _find_cached(work_dir, title)
        if not cached:
            info = ydl.extract_info(url, download=True)
            if info is None:
                raise ValueError(f"Download failed for: {url}")
            cached = Path(ydl.prepare_filename(info))

    # TODO: DEV ONLY — remove before v1
    if dev_trim:
        return _trim_local(cached, _DEV_TRIM_SECONDS)

    return cached


def _find_cached(work_dir: Path, title: str) -> Path | None:
    """Return path to cached file matching title stem (any extension), or None."""
    for p in work_dir.iterdir():
        if p.stem == title:
            return p
    return None
