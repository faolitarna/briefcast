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
