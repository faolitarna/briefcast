import argparse
import hashlib
import logging
import sys
from pathlib import Path
from typing import Any

from rich.progress import BarColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn, TimeRemainingColumn

from briefcast.config import RESULTS_DIR, Settings, require_api_key
from briefcast.errors import (
    AssembleFailed,
    CompressFailed,
    DownloadFailed,
    InvalidURL,
    LLMFailed,
    NoHighlightsFound,
    RequestRejected,
    TranscriptionFailed,
    TranscriptionTimedOut,
    TrimFailed,
    TTSFailed,
)
from briefcast.logging_config import console, setup_logging
from briefcast.models import AudioSegment, ExtractionResult, SpeechResult, TranscriptionResult
from briefcast.tools.ffmpeg import concat_to_m4a
from briefcast.tools.highlight_extractor import extract_highlights
from briefcast.tools.local_audio import import_audio
from briefcast.tools.transcription import transcribe_audio
from briefcast.tools.tts import synthesise_audio
from briefcast.tools.youtube import download_audio

logger = logging.getLogger(__name__)

_LANG_NAMES = {"EN": "English", "PL": "Polish", "DE": "German"}
# Transcripts name the language as "pl" or "Polish", which depends on the OpenRouter provider.
# Old transcripts in the cache, from ElevenLabs Scribe, contain 3-letter codes such as "pol".
_LANG_BY_TRANSCRIPT_NAME = {
    **{name.upper(): code for code, name in _LANG_NAMES.items()},
    "ENG": "EN",
    "POL": "PL",
    "DEU": "DE",
}


def _format_cost(cost: float) -> str:
    """A zero cost means the step reused its cache, so say that instead of $0.0000."""
    return f"~${cost:.4f}" if cost > 0 else "$0 (cached)"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="briefcast")
    parser.add_argument("source", nargs="?", help="Audio file or YouTube URL")
    parser.add_argument("--lang", choices=list(_LANG_NAMES), default=None)
    parser.add_argument(
        "--trim",
        type=int,
        default=None,
        metavar="SECONDS",
        help="Trim input audio to N seconds (useful for quick iteration)",
    )
    return parser.parse_args()


def _find_source_file(source: str) -> Path | None:
    """Return the path of an audio file, or None if source is a URL. Exit if the file does not exist."""
    if "://" in source:
        return None
    source_file = Path(source)
    if not source_file.is_file():
        logger.error("File not found: %s", source)
        sys.exit(1)
    return source_file


def _make_work_dir(source: str, source_file: Path | None) -> Path:
    """Make the folder for the saved results. A file is known by its content, so changed audio gets a new folder."""
    if source_file:
        with source_file.open("rb") as audio:
            source_hash = hashlib.file_digest(audio, "sha256")
    else:
        source_hash = hashlib.sha256(source.encode())
    # A hash has no characters that are unsafe in a path; 16 hex chars = low collision risk.
    work_dir = RESULTS_DIR / source_hash.hexdigest()[:16]
    work_dir.mkdir(parents=True, exist_ok=True)
    return work_dir


def _make_progress() -> Progress:
    return Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        TimeRemainingColumn(),
        console=console,
        transient=False,
    )


def _download(url: str, work_dir: Path, trim_seconds: int | None, progress: Progress) -> Path:
    logger.info("Downloading: %s", url)
    task = progress.add_task("Downloading...", total=None)

    def on_progress(pct: float, spd: str, eta: str) -> None:
        progress.update(task, total=100, completed=pct, description=f"Downloading... {spd}  ETA {eta}")

    try:
        audio_path = download_audio(url, work_dir, trim_seconds=trim_seconds, on_progress=on_progress)
    except InvalidURL as exc:
        logger.error("Invalid URL: %s", exc)
        sys.exit(1)
    except DownloadFailed as exc:
        logger.error("Download failed: %s", exc)
        sys.exit(1)
    progress.update(task, total=100, completed=100, description="Downloaded")
    logger.info("Saved to: %s", audio_path)
    return audio_path


def _get_audio(
    source: str, source_file: Path | None, work_dir: Path, trim_seconds: int | None, progress: Progress
) -> Path:
    try:
        if source_file:
            logger.info("Using audio file: %s", source_file)
            return import_audio(source_file, work_dir, trim_seconds=trim_seconds)
        return _download(source, work_dir, trim_seconds, progress)
    except TrimFailed as exc:
        logger.error("Trim failed: %s", exc)
        sys.exit(1)


def _transcribe(audio_path: Path, progress: Progress) -> TranscriptionResult:
    logger.info("Transcribing...")
    task = progress.add_task("Transcribing...", total=None)
    try:
        transcription = transcribe_audio(audio_path)
    except TranscriptionTimedOut as exc:
        logger.error("Transcription timed out. The podcast may be too long: %s", exc)
        sys.exit(1)
    except (CompressFailed, TranscriptionFailed, RequestRejected) as exc:
        logger.error("Transcription failed: %s", exc)
        sys.exit(1)
    progress.update(task, total=1, completed=1, description="Transcribed")
    return transcription


def _detect_language(transcript: dict[str, Any]) -> str:
    """Return the language code of the transcript. Exit if briefcast does not support the language."""
    word_count = len(transcript["text"].split())
    logger.info("Done — language: %s, words: %d", transcript.get("language_code"), word_count)

    raw_lang = str(transcript.get("language_code", "")).upper()
    input_lang = _LANG_BY_TRANSCRIPT_NAME.get(raw_lang, raw_lang)
    if input_lang not in _LANG_NAMES:
        logger.error("Unsupported input language: '%s'. Supported: %s", raw_lang, ", ".join(_LANG_NAMES))
        sys.exit(1)
    return input_lang


def _extract(transcript: dict[str, Any], cache_path: Path, lang: str) -> ExtractionResult:
    logger.info("Extracting highlights...")
    try:
        return extract_highlights(
            transcript["text"],
            cache_path,
            duration_secs=transcript["audio_duration_secs"],
            output_language=_LANG_NAMES[lang],
        )
    except NoHighlightsFound as exc:
        logger.info("No highlights found: %s", exc)
        sys.exit(0)
    except (LLMFailed, RequestRejected) as exc:
        logger.error("Extraction failed: %s", exc)
        sys.exit(1)


def _build_segments(result: ExtractionResult, file_tag: str) -> list[AudioSegment]:
    """Return the audio pieces in playing order. The assembly step puts a pause between them, also after a title."""
    segments = [AudioSegment(text=result.overview, cache_name=f"overview_{file_tag}")]
    for i, chapter in enumerate(result.chapters):
        segments.append(AudioSegment(text=chapter.title, cache_name=f"ch_{i}_title_{file_tag}"))
        segments.append(AudioSegment(text=chapter.script, cache_name=f"ch_{i}_script_{file_tag}"))
    segments.append(AudioSegment(text=result.closing, cache_name=f"closing_{file_tag}"))
    return segments


def _synthesise(segments: list[AudioSegment], work_dir: Path, lang: str, progress: Progress) -> SpeechResult:
    task = progress.add_task("Synthesising...", total=len(segments))
    try:
        speech = synthesise_audio(
            segments,
            work_dir,
            lang=lang,
            on_segment_done=lambda _i: progress.advance(task),
        )
    except (TTSFailed, RequestRejected) as exc:
        logger.error("TTS failed: %s", exc)
        sys.exit(1)
    progress.update(task, description="Synthesised")
    return speech


def _assemble(audio_paths: list[Path], output_path: Path) -> Path:
    logger.info("Assembling audio...")
    try:
        return concat_to_m4a(audio_paths, output_path)
    except AssembleFailed as exc:
        logger.error("Assembly failed: %s", exc)
        sys.exit(1)


def _log_costs(transcription_cost: float, llm_cost: float, tts_cost: float) -> None:
    logger.info(
        "Cost summary — transcription: %s | LLM: %s | TTS: %s | total: ~$%.4f",
        _format_cost(transcription_cost),
        _format_cost(llm_cost),
        _format_cost(tts_cost),
        transcription_cost + llm_cost + tts_cost,
    )


def _check_api_key() -> None:
    """Exit if the OpenRouter key is missing, because every run needs it."""
    try:
        require_api_key(Settings())
    except RequestRejected as exc:
        logger.error("%s", exc)
        sys.exit(1)


def main() -> None:
    args = _parse_args()
    setup_logging()

    if not args.source:
        logger.info("Usage: briefcast <audio-file-or-youtube-url> [--lang EN|PL|DE] [--trim SECONDS]")
        sys.exit(1)
    _check_api_key()
    if args.trim is not None:
        logger.info("Trimming audio to %ds", args.trim)

    source_file = _find_source_file(args.source)
    work_dir = _make_work_dir(args.source, source_file)
    with _make_progress() as progress:
        audio_path = _get_audio(args.source, source_file, work_dir, args.trim, progress)
        transcription = _transcribe(audio_path, progress)
        input_lang = _detect_language(transcription.data)

        # Default output language = detected input language.
        lang = args.lang or input_lang
        trim_tag = f"_trim{args.trim}" if args.trim is not None else ""
        file_tag = f"{lang.lower()}{trim_tag}"

        result = _extract(transcription.data, work_dir / f"chapters_{file_tag}.json", lang)

        logger.info("Synthesising overview, %d chapter(s), closing...", len(result.chapters))
        speech = _synthesise(_build_segments(result, file_tag), work_dir, lang, progress)
        output_path = _assemble(speech.audio_paths, work_dir / f"output_{file_tag}.m4a")

        _log_costs(transcription.cost, result.llm_cost, speech.cost)
        logger.info("Done: %s", output_path)
