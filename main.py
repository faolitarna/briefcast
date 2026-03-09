import sys

from briefcast.tools.youtube import download_audio

# DEV ONLY — remove before v1
DEV_TRIM = True

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python main.py <youtube-url>")
        sys.exit(1)

    if DEV_TRIM:
        print("[DEV] Trimming to 30s — remove DEV_TRIM before v1")

    url = sys.argv[1]
    print(f"Downloading: {url}")
    path = download_audio(url, dev_trim=DEV_TRIM)
    print(f"Saved to: {path}")
