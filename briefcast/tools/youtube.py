import os

import yt_dlp


def download_audio(url: str, output_dir: str = "./tmp", dev_trim: bool = False) -> str:
    """Download audio from a YouTube URL. Returns the output file path.

    Caches to output_dir — skips download if the file already exists.
    """
    os.makedirs(output_dir, exist_ok=True)

    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": f"{output_dir}/%(title)s.%(ext)s",
        "quiet": True,
        "remote_components": {"ejs:github"},  # required for YouTube n-challenge solving
    }

    # TODO: DEV ONLY — remove before v1
    if dev_trim:
        ydl_opts["download_ranges"] = lambda _, __: [{"start_time": 0, "end_time": 30}]
        ydl_opts["force_keyframes_at_cuts"] = True

    # Resolve filename via metadata fetch (download=False) to check cache before downloading.
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:  # type: ignore[arg-type] — _Params is @type_check_only, can't be imported at runtime
        info = ydl.extract_info(url, download=False)
        if info is None:
            raise ValueError(f"Could not retrieve video info for: {url}")
        filename = ydl.prepare_filename(info)

    if os.path.exists(filename):
        return filename

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:  # type: ignore[arg-type]
        ydl.extract_info(url, download=True)

    return filename
