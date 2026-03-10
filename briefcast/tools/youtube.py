import os

import yt_dlp


def download_audio(url: str, output_dir: str = "./tmp", dev_trim: bool = False) -> str:
    """Download audio from a YouTube URL. Returns the output file path.

    Caches to output_dir — skips download if the file already exists.
    """
    os.makedirs(output_dir, exist_ok=True)

    ydl_opts = {
        "format": "bestaudio[ext=webm]/bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": f"{output_dir}/%(title)s.%(ext)s",
        "quiet": True,
        "remote_components": {"ejs:github"},  # required for YouTube n-challenge solving
    }

    # TODO: DEV ONLY — remove before v1
    if dev_trim:
        ydl_opts["download_ranges"] = lambda _, __: [{"start_time": 0, "end_time": 30}]
        ydl_opts["force_keyframes_at_cuts"] = True

    # Resolve title via metadata fetch to check cache before downloading.
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:  # type: ignore[arg-type] — _Params is @type_check_only, can't be imported at runtime
        info = ydl.extract_info(url, download=False)
        if info is None:
            raise ValueError(f"Could not retrieve video info for: {url}")
        title = info.get("title") or ""

    # Cache check: scan directory for a file whose stem matches the title.
    cached = _find_cached(output_dir, title)
    if cached:
        return cached

    # Download; after download the info dict has the correct ext for prepare_filename.
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:  # type: ignore[arg-type]
        info = ydl.extract_info(url, download=True)
        if info is None:
            raise ValueError(f"Download failed for: {url}")
        return ydl.prepare_filename(info)


def _find_cached(output_dir: str, title: str) -> str | None:
    """Return path to cached file matching title (any extension), or None."""
    for name in os.listdir(output_dir):
        if os.path.splitext(name)[0] == title:
            return os.path.join(output_dir, name)
    return None
