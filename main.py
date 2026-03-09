import sys
import yt_dlp


def download_audio(url: str, output_dir: str = "./tmp") -> str:
    """Download audio from a YouTube URL. Returns the output file path."""
    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": f"{output_dir}/%(title)s.%(ext)s",
        "quiet": False,
    }

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        return ydl.prepare_filename(info)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python main.py <youtube-url>")
        sys.exit(1)

    url = sys.argv[1]
    print(f"Downloading: {url}")
    path = download_audio(url)
    print(f"Saved to: {path}")
