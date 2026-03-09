import sys

from dotenv import load_dotenv

load_dotenv()  # load .env before any SDK imports read env vars

from briefcast.tools.elevenlabs import transcribe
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

    print("Transcribing...")
    transcript = transcribe(path)
    word_count = sum(1 for w in transcript.get("words", []) if w.get("type") == "word")
    print(f"Done — language: {transcript.get('language_code')}, words: {word_count}")
