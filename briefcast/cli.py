import hashlib
import logging
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from briefcast.config import RESULTS_DIR, Settings, require_api_key
from briefcast.errors import BriefcastError, NoHighlightsFound, SourceNotFound, UnsupportedLanguage
from briefcast.logging_config import console, setup_logging
from briefcast.models import AudioSegment, ExtractionResult, SpeechResult, TranscriptionResult
from briefcast.run_report import RunReport, format_duration
from briefcast.tools.ffmpeg import concat_to_m4a
from briefcast.tools.highlight_extractor import extract_highlights
from briefcast.tools.local_audio import import_audio
from briefcast.tools.transcription import transcribe_audio
from briefcast.tools.tts import synthesise_audio
from briefcast.tools.youtube import download_audio

logger = logging.getLogger(__name__)


class Language(StrEnum):
    EN = "EN"
    PL = "PL"
    DE = "DE"


_LANG_NAMES = {Language.EN: "English", Language.PL: "Polish", Language.DE: "German"}
# Transcripts name the language as "pl" or "Polish", which depends on the OpenRouter provider.
# Old transcripts in the cache, from ElevenLabs Scribe, contain 3-letter codes such as "pol".
_LANG_BY_TRANSCRIPT_NAME = {
    **{lang.value: lang for lang in Language},
    **{name.upper(): lang for lang, name in _LANG_NAMES.items()},
    "ENG": Language.EN,
    "POL": Language.PL,
    "DEU": Language.DE,
}


def _find_source_file(source: str) -> Path | None:
    """Return the path of an audio file, or None if source is a URL."""
    if "://" in source:
        return None
    source_file = Path(source)
    if not source_file.is_file():
        raise SourceNotFound(f"File not found: {source}")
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


def _describe_run(source: str, source_file: Path | None, trim_seconds: int | None, lang: Language | None) -> str:
    name = source_file.name if source_file else source
    trimmed = f", first {trim_seconds} s" if trim_seconds is not None else ""
    # Without --lang, the language is not known before the transcript.
    target = f" → {_LANG_NAMES[lang]}" if lang is not None else ""
    return f"{name}{trimmed}{target}"


def _get_audio(
    source: str, source_file: Path | None, work_dir: Path, trim_seconds: int | None, report: RunReport
) -> Path:
    if source_file and trim_seconds is None:
        return import_audio(source_file, work_dir)
    if source_file:
        with report.step("Trim") as step:
            trimmed_path = import_audio(source_file, work_dir, trim_seconds=trim_seconds)
            step.finish(f"first {trim_seconds} s")
        return trimmed_path
    with report.step("Download") as step:
        download = download_audio(
            source,
            work_dir,
            trim_seconds=trim_seconds,
            on_progress=lambda percent, speed, eta: step.show_progress(f"{percent:.0f}%  {speed}  {eta} left"),
        )
        step.finish("from YouTube", saved=download.saved)
    return download.audio_path


def _find_language(transcription: TranscriptionResult) -> Language | None:
    return _LANG_BY_TRANSCRIPT_NAME.get(transcription.data["language_code"].upper())


def _name_unsupported_language(transcription: TranscriptionResult) -> str:
    return str(transcription.data["language_code"] or "unknown")


def _transcribe(audio_path: Path, report: RunReport) -> TranscriptionResult:
    with report.step("Transcript") as step:
        transcription = transcribe_audio(audio_path)
        logger.info("Transcript: %d words, from %s", len(transcription.data["text"].split()), audio_path)
        lang = _find_language(transcription)
        language_name = _name_unsupported_language(transcription) if lang is None else _LANG_NAMES[lang]
        duration = format_duration(transcription.data["audio_duration_secs"])
        step.finish(
            f"{language_name}, {duration}",
            cost=transcription.cost,
            saved=transcription.saved,
        )
    return transcription


def _require_supported_language(transcription: TranscriptionResult) -> Language:
    lang = _find_language(transcription)
    if lang is None:
        solution = f"Use a podcast in one of these languages: {', '.join(_LANG_NAMES.values())}."
        raise UnsupportedLanguage(
            f"Unsupported input language: {_name_unsupported_language(transcription)}", solution=solution
        )
    return lang


def _summarise(
    transcription: TranscriptionResult, cache_path: Path, lang: Language, report: RunReport
) -> ExtractionResult:
    with report.step("Summary") as step:
        summary = extract_highlights(
            transcription.data["text"],
            cache_path,
            duration_secs=transcription.data["audio_duration_secs"],
            output_language=_LANG_NAMES[lang],
        )
        chapter_count = len(summary.chapters)
        step.finish(
            f"{chapter_count} chapter{'' if chapter_count == 1 else 's'}", cost=summary.llm_cost, saved=summary.saved
        )
    return summary


def _build_segments(result: ExtractionResult, file_tag: str) -> list[AudioSegment]:
    """Return the audio pieces in playing order. The assembly step puts a pause between them, also after a title."""
    segments = [AudioSegment(text=result.overview, cache_name=f"overview_{file_tag}")]
    for i, chapter in enumerate(result.chapters):
        segments.append(AudioSegment(text=chapter.title, cache_name=f"ch_{i}_title_{file_tag}"))
        segments.append(AudioSegment(text=chapter.script, cache_name=f"ch_{i}_script_{file_tag}"))
    segments.append(AudioSegment(text=result.closing, cache_name=f"closing_{file_tag}"))
    return segments


def _synthesise(segments: list[AudioSegment], work_dir: Path, lang: Language, report: RunReport) -> SpeechResult:
    with report.step("Speech") as step:
        speech = synthesise_audio(
            segments,
            work_dir,
            lang=lang,
            on_segment_done=lambda index: step.show_progress(f"{index + 1} of {len(segments)} parts"),
        )
        step.finish(f"{len(segments)} parts", cost=speech.cost, saved=speech.saved)
    return speech


def _assemble(audio_paths: list[Path], output_path: Path, report: RunReport) -> None:
    with report.step("Audio") as step:
        concat_to_m4a(audio_paths, output_path)
        step.finish("joined")


def _run_pipeline(source: str, chosen_lang: Language | None, trim_seconds: int | None, report: RunReport) -> None:
    require_api_key(Settings())  # Every run needs the key, so stop before any work if it is missing.
    source_file = _find_source_file(source)
    work_dir = _make_work_dir(source, source_file)
    report.start(_describe_run(source, source_file, trim_seconds, chosen_lang))

    audio_path = _get_audio(source, source_file, work_dir, trim_seconds, report)
    transcription = _transcribe(audio_path, report)
    podcast_lang = _require_supported_language(transcription)
    lang = chosen_lang or podcast_lang
    trim_tag = f"_trim{trim_seconds}" if trim_seconds is not None else ""
    file_tag = f"{lang.lower()}{trim_tag}"

    summary = _summarise(transcription, work_dir / f"chapters_{file_tag}.json", lang, report)
    speech = _synthesise(_build_segments(summary, file_tag), work_dir, lang, report)
    output_path = work_dir / f"output_{file_tag}.m4a"
    _assemble(speech.audio_paths, output_path, report)
    report.finish(output_path)


# The mark \b keeps the line breaks of the paragraph that follows it.
_HELP_EPILOG = """\b
Examples:
  briefcast podcast.mp3
  briefcast "https://www.youtube.com/watch?v=..." --lang PL

A 30-minute podcast costs about $0.06. The same file or address reuses saved results.
"""

# Without the markup mode, Typer prints plain text. Without the pretty errors, a bug shows a normal traceback.
app = typer.Typer(add_completion=False, rich_markup_mode=None, pretty_exceptions_enable=False)


@app.command(epilog=_HELP_EPILOG)
def make_brief_podcast(
    context: typer.Context,
    source: Annotated[
        str | None, typer.Argument(metavar="SOURCE", help="Audio file or YouTube URL", show_default=False)
    ] = None,
    lang: Annotated[
        Language | None,
        typer.Option(
            metavar="|".join(Language),
            help="Language of the summary. Default: the language of the podcast.",
            show_default=False,
        ),
    ] = None,
    trim: Annotated[
        int | None,
        typer.Option(
            metavar="SECONDS", help="Use only the start of the podcast, for a cheap test.", show_default=False
        ),
    ] = None,
    verbose: Annotated[bool, typer.Option("--verbose", help="Show technical details.")] = False,
) -> None:
    """Turn a long podcast into a short audio summary."""
    if source is None:
        typer.echo(context.get_help())
        raise typer.Exit(2)
    setup_logging(verbose=verbose)
    report = RunReport(console)
    try:
        _run_pipeline(source, lang, trim, report)
    except NoHighlightsFound as reason:
        # The run worked, so it has no error code.
        report.show_error(reason, mark="–")
    except BriefcastError as error:
        report.show_error(error)
        raise typer.Exit(1) from error
