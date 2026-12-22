import argparse
import hashlib
import logging
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from rich.progress import BarColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn, TimeRemainingColumn

from briefcast.errors import (
    AssembleFailed,
    CompressFailed,
    DownloadFailed,
    InvalidURL,
    LLMFailed,
    NoHighlightsFound,
    QuotaExceeded,
    RequestRejected,
    TranscriptionFailed,
    TranscriptionTimedOut,
    TTSFailed,
)
from briefcast.logging_config import console, setup_logging
from briefcast.models import AudioSegment, ExtractionResult, TranscriptionResult
from briefcast.tools.elevenlabs import check_quota, synthesise_audio
from briefcast.tools.ffmpeg import concat_to_m4a
from briefcast.tools.highlight_extractor import extract_highlights
from briefcast.tools.transcription import transcribe_audio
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

# ELEVENLABS_COST_PER_1K_CHARS: USD per 1,000 characters. Default 0.30 (free/Creator PAYG rate).
# Check your rate at elevenlabs.io/app/billing → Usage based billing.
_DEFAULT_COST_PER_1K_CHARS = "0.30"


def _format_cost(cost: float) -> str:
    """A zero cost means the step reused its cache, so say that instead of $0.0000."""
    return f"~${cost:.4f}" if cost > 0 else "$0 (cached)"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="briefcast")
    parser.add_argument("url", nargs="?")
    parser.add_argument("--lang", choices=list(_LANG_NAMES), default=None)
    parser.add_argument(
        "--trim",
        type=int,
        default=None,
        metavar="SECONDS",
        help="Trim input audio to N seconds (useful for quick iteration)",
    )
    return parser.parse_args()


def _make_work_dir(url: str) -> Path:
    # Hash avoids filesystem-unsafe chars from URLs; 16 hex chars = low collision risk.
    url_hash = hashlib.sha256(url.encode()).hexdigest()[:16]
    work_dir = Path("tmp") / url_hash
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


def _extract(transcript_text: str, cache_path: Path, lang: str) -> ExtractionResult:
    logger.info("Extracting highlights...")
    try:
        return extract_highlights(transcript_text, cache_path, output_language=_LANG_NAMES[lang])
    except NoHighlightsFound as exc:
        logger.info("No highlights found: %s", exc)
        sys.exit(0)
    except (LLMFailed, RequestRejected) as exc:
        logger.error("Extraction failed: %s", exc)
        sys.exit(1)


def _read_cost_per_1k_chars() -> float:
    raw_cost = os.environ.get("ELEVENLABS_COST_PER_1K_CHARS", _DEFAULT_COST_PER_1K_CHARS)
    try:
        return float(raw_cost)
    except ValueError:
        logger.warning(
            "Invalid ELEVENLABS_COST_PER_1K_CHARS=%r — using default %s",
            raw_cost,
            _DEFAULT_COST_PER_1K_CHARS,
        )
        return float(_DEFAULT_COST_PER_1K_CHARS)


def _check_tts_quota(result: ExtractionResult) -> float:
    """Return the estimated cost of the speech. Exit if the ElevenLabs quota is too small for it."""
    cost_per_1k = _read_cost_per_1k_chars()
    chapter_chars = sum(len(c.title) + len(c.script) for c in result.chapters)
    total_chars = len(result.overview) + chapter_chars + len(result.closing)
    estimated_cost = total_chars / 1000 * cost_per_1k
    logger.info(
        "Checking ElevenLabs quota (%d chars needed, ~$%.4f at $%.2f/1k chars)...",
        total_chars,
        estimated_cost,
        cost_per_1k,
    )
    try:
        check_quota(total_chars)
    except QuotaExceeded as exc:
        logger.error("Quota exceeded: %s", exc)
        sys.exit(1)
    logger.info("Quota OK.")
    return estimated_cost


def _build_segments(result: ExtractionResult, file_tag: str) -> list[AudioSegment]:
    """Return the audio pieces in playing order: overview → chapters → closing."""
    return [
        AudioSegment(text=result.overview, cache_name=f"overview_{file_tag}"),
        *[
            AudioSegment(text=f'{ch.title}<break time="1.5s"/>{ch.script}', cache_name=f"ch_{i}_{file_tag}")
            for i, ch in enumerate(result.chapters)
        ],
        AudioSegment(text=result.closing, cache_name=f"closing_{file_tag}"),
    ]


def _synthesise(segments: list[AudioSegment], work_dir: Path, lang: str, progress: Progress) -> list[Path]:
    task = progress.add_task("Synthesising...", total=len(segments))
    try:
        audio_paths = synthesise_audio(
            segments,
            work_dir,
            lang=lang,
            on_segment_done=lambda _i: progress.advance(task),
        )
    except TTSFailed as exc:
        logger.error("TTS failed: %s", exc)
        sys.exit(1)
    progress.update(task, description="Synthesised")
    return audio_paths


def _assemble(audio_paths: list[Path], output_path: Path) -> Path:
    logger.info("Assembling audio...")
    try:
        return concat_to_m4a(audio_paths, output_path)
    except AssembleFailed as exc:
        logger.error("Assembly failed: %s", exc)
        sys.exit(1)


def _log_costs(transcription_cost: float, llm_cost: float, tts_cost: float) -> None:
    logger.info(
        "Cost summary — transcription: %s | LLM: %s | TTS: ~$%.4f | total: ~$%.4f",
        _format_cost(transcription_cost),
        _format_cost(llm_cost),
        tts_cost,
        transcription_cost + llm_cost + tts_cost,
    )


def main() -> None:
    load_dotenv()
    args = _parse_args()
    setup_logging()

    if not args.url:
        logger.info("Usage: briefcast <youtube-url> [--lang EN|PL|DE] [--trim SECONDS]")
        sys.exit(1)
    if args.trim is not None:
        logger.info("Trimming audio to %ds", args.trim)

    work_dir = _make_work_dir(args.url)
    with _make_progress() as progress:
        audio_path = _download(args.url, work_dir, args.trim, progress)
        transcription = _transcribe(audio_path, progress)
        input_lang = _detect_language(transcription.data)

        # Default output language = detected input language.
        lang = args.lang or input_lang
        trim_tag = f"_trim{args.trim}" if args.trim is not None else ""
        file_tag = f"{lang.lower()}{trim_tag}"

        result = _extract(transcription.data["text"], work_dir / f"chapters_{file_tag}.json", lang)
        tts_cost = _check_tts_quota(result)

        logger.info("Synthesising overview, %d chapter(s), closing...", len(result.chapters))
        audio_paths = _synthesise(_build_segments(result, file_tag), work_dir, lang, progress)
        output_path = _assemble(audio_paths, work_dir / f"output_{file_tag}.m4a")

        _log_costs(transcription.cost, result.llm_cost, tts_cost)
        logger.info("Done: %s", output_path)
