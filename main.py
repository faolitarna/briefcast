import hashlib
import sys

from dotenv import load_dotenv

load_dotenv()  # load .env before any SDK imports read env vars

from briefcast.errors import LLMFailed, NoHighlightsFound
from briefcast.tools.elevenlabs import transcribe
from briefcast.tools.extractor import extract
from briefcast.tools.youtube import download_audio

# DEV ONLY — remove before v1
DEV_TRIM = True

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python main.py <youtube-url>")
        sys.exit(1)

    if DEV_TRIM:
        print("[DEV] Trimming to 120s — remove DEV_TRIM before v1")

    url = sys.argv[1]
    url_hash = hashlib.sha256(url.encode()).hexdigest()[:16]  # cache key prefix — 16 hex chars is collision-safe for local tmp files

    print(f"Downloading: {url}")
    path = download_audio(url, dev_trim=DEV_TRIM)
    print(f"Saved to: {path}")

    print("Transcribing...")
    transcript = transcribe(path)
    word_count = sum(1 for w in transcript.get("words", []) if w.get("type") == "word")  # Scribe "words" array mixes word tokens and punctuation/spacing tokens
    print(f"Done — language: {transcript.get('language_code')}, words: {word_count}")

    print("Extracting highlights...")
    try:
        chapters = extract(transcript["text"], url_hash)
    except NoHighlightsFound as exc:
        print(f"No highlights found: {exc}")
        sys.exit(0)  # successful run, just nothing to emit
    except LLMFailed as exc:
        print(f"Extraction failed: {exc}")
        sys.exit(1)

    for i, chapter in enumerate(chapters, start=1):
        if i > 1:
            print()
        print(f"=== Chapter {i}: {chapter.title} ===")
        print(chapter.script)
        print()
        print("Supporting quotes:")
        for quote in chapter.quotes:
            print(f'  - "{quote}"')
