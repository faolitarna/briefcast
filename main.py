import hashlib
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # load .env before any SDK imports read env vars

from briefcast.errors import AssembleFailed, LLMFailed, NoHighlightsFound, TTSFailed
from briefcast.tools.elevenlabs import synthesise_chapters, transcribe
from briefcast.tools.extractor import extract
from briefcast.tools.ffmpeg import concat_to_m4a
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
    url_hash = hashlib.sha256(url.encode()).hexdigest()[:16]

    work_dir = Path("tmp") / url_hash
    work_dir.mkdir(parents=True, exist_ok=True)

    print(f"Downloading: {url}")
    path = download_audio(url, work_dir, dev_trim=DEV_TRIM)
    print(f"Saved to: {path}")

    print("Transcribing...")
    transcript = transcribe(path)
    word_count = sum(
        1 for w in transcript.get("words", []) if w.get("type") == "word"
    )
    print(f"Done — language: {transcript.get('language_code')}, words: {word_count}")

    print("Extracting highlights...")
    try:
        chapters = extract(transcript["text"], work_dir / "chapters.json")
    except NoHighlightsFound as exc:
        print(f"No highlights found: {exc}")
        sys.exit(0)
    except LLMFailed as exc:
        print(f"Extraction failed: {exc}")
        sys.exit(1)

    print(f"Synthesising {len(chapters)} chapter(s)...")
    try:
        chapter_paths = synthesise_chapters(chapters, work_dir)
    except TTSFailed as exc:
        print(f"TTS failed: {exc}")
        sys.exit(1)

    print("Assembling audio...")
    try:
        output_path = concat_to_m4a(chapter_paths, work_dir / "output.m4a")
    except AssembleFailed as exc:
        print(f"Assembly failed: {exc}")
        sys.exit(1)

    print(f"Done: {output_path}")
