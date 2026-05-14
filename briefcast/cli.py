import argparse
import hashlib
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # load .env before any SDK imports read env vars

from briefcast.errors import (
    AssembleFailed,
    DownloadFailed,
    InvalidURL,
    LLMFailed,
    NoHighlightsFound,
    QuotaExceeded,
    TranscriptionFailed,
    TTSFailed,
)
from briefcast.tools.elevenlabs import check_quota, synthesise_chapters, transcribe
from briefcast.tools.highlight_extractor import extract
from briefcast.tools.ffmpeg import concat_to_m4a
from briefcast.tools.youtube import download_audio

_LANG_NAMES = {"EN": "English", "PL": "Polish", "DE": "German"}
# ElevenLabs Scribe returns ISO 639-2 codes (e.g. "pol"); pipeline uses 2-letter codes.
_ISO3_TO_LANG = {"ENG": "EN", "POL": "PL", "DEU": "DE"}


def main() -> None:
    parser = argparse.ArgumentParser(prog="briefcast", add_help=True)
    parser.add_argument("url", nargs="?")
    parser.add_argument("--lang", choices=list(_LANG_NAMES), default=None)
    parser.add_argument("--trim", type=int, default=None, metavar="SECONDS", help="Trim input audio to N seconds (for development)")
    args = parser.parse_args()

    if not args.url:
        print("Usage: briefcast <youtube-url> [--lang EN|PL|DE]")
        sys.exit(1)

    url = args.url

    if args.trim:
        print(f"[DEV] Trimming to {args.trim}s")

    # Hash avoids filesystem-unsafe chars from URLs; 16 hex chars = low collision risk.
    url_hash = hashlib.sha256(url.encode()).hexdigest()[:16]

    work_dir = Path("tmp") / url_hash
    work_dir.mkdir(parents=True, exist_ok=True)

    print(f"Downloading: {url}")
    try:
        path = download_audio(url, work_dir, trim_seconds=args.trim)
    except InvalidURL as exc:
        print(f"Invalid URL: {exc}")
        sys.exit(1)
    except DownloadFailed as exc:
        print(f"Download failed: {exc}")
        sys.exit(1)
    print(f"Saved to: {path}")

    print("Transcribing...")
    try:
        transcript = transcribe(path)
    except TranscriptionFailed as exc:
        print(f"Transcription failed: {exc}")
        sys.exit(1)
    except QuotaExceeded as exc:
        print(f"Quota exceeded: {exc}")
        sys.exit(1)
    word_count = sum(
        1 for w in transcript.get("words", []) if w.get("type") == "word"
    )
    raw_lang = transcript.get("language_code", "").upper()
    input_lang = _ISO3_TO_LANG.get(raw_lang, raw_lang)
    print(f"Done — language: {transcript.get('language_code')}, words: {word_count}")

    if input_lang not in _LANG_NAMES:
        print(f"Unsupported input language: '{raw_lang}'. Supported: {', '.join(_LANG_NAMES)}")
        sys.exit(1)

    # Default output language = detected input language (e.g. Polish podcast → Polish highlights).
    lang = args.lang or input_lang

    print("Extracting highlights...")
    try:
        chapters = extract(
            transcript["text"],
            work_dir / f"chapters_{lang.lower()}.json",
            output_language=_LANG_NAMES[lang],
        )
    except NoHighlightsFound as exc:
        print(f"No highlights found: {exc}")
        sys.exit(0)
    except LLMFailed as exc:
        print(f"Extraction failed: {exc}")
        sys.exit(1)

    total_chars = sum(len(c.title) + len(c.script) for c in chapters)
    print(f"Checking ElevenLabs quota ({total_chars} chars needed)...")
    try:
        check_quota(total_chars)
    except QuotaExceeded as exc:
        print(f"Quota exceeded: {exc}")
        sys.exit(1)

    print(f"Synthesising {len(chapters)} chapter(s)...")
    try:
        chapter_paths = synthesise_chapters(chapters, work_dir, lang=lang)
    except TTSFailed as exc:
        print(f"TTS failed: {exc}")
        sys.exit(1)

    print("Assembling audio...")
    try:
        output_path = concat_to_m4a(chapter_paths, work_dir / f"output_{lang.lower()}.m4a")
    except AssembleFailed as exc:
        print(f"Assembly failed: {exc}")
        sys.exit(1)

    print(f"Done: {output_path}")
