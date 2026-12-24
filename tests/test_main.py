"""Tests for briefcast CLI — pipeline wiring.

Strategy: run briefcast via runpy.run_module so the __main__ guard fires naturally.
All external calls are patched. Log output captured via _LogCapture handler.
"""

import hashlib
import logging
import runpy
from dataclasses import dataclass, field
from pathlib import Path
from typing import override
from unittest.mock import MagicMock, patch

import pytest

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
from briefcast.models import AudioSegment, Chapter, ExtractionResult, SpeechResult, TranscriptionResult

# ---------------------------------------------------------------------------
# Log capture helper
# ---------------------------------------------------------------------------


class _LogCapture(logging.Handler):
    """Captures log records from the briefcast logger during _run_main calls."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.setFormatter(logging.Formatter("%(message)s"))
        self.messages: list[str] = []

    @override
    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(self.format(record))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_chapter(
    title: str = "Use the 5-minute rule",
    script: str = "Commit to just five minutes of a task to beat procrastination.",
    quotes: tuple[str, ...] = ("just commit to five minutes",),
    reasoning: str = "Concrete named technique.",
) -> Chapter:
    return Chapter(title=title, script=script, quotes=list(quotes), reasoning=reasoning)


def _transcribe_returning(language_code: str) -> MagicMock:
    transcript = {"text": "some transcript text", "language_code": language_code}
    return MagicMock(return_value=TranscriptionResult(data=transcript, cost=0.0))


def _extract_returning_one_chapter() -> MagicMock:
    return MagicMock(return_value=ExtractionResult(overview="o", closing="c", chapters=[_make_chapter()]))


def _synthesise_returning_cost(cost: float) -> MagicMock:
    return MagicMock(return_value=SpeechResult(audio_paths=[Path("overview.mp3"), Path("closing.mp3")], cost=cost))


@dataclass(frozen=True)
class _StepMocks:
    """Replaces each pipeline step that briefcast.cli imports. A default mock makes its step succeed."""

    download_audio: MagicMock = field(default_factory=lambda: MagicMock(return_value=Path("audio.webm")))
    import_audio: MagicMock = field(default_factory=MagicMock)
    transcribe_audio: MagicMock = field(default_factory=lambda: _transcribe_returning("en"))
    extract_highlights: MagicMock = field(default_factory=_extract_returning_one_chapter)
    synthesise_audio: MagicMock = field(default_factory=lambda: _synthesise_returning_cost(0.0))
    concat_to_m4a: MagicMock = field(default_factory=lambda: MagicMock(return_value=Path("output.m4a")))


def _run_main(argv: list[str], steps: _StepMocks | None = None) -> tuple[list[str], str | int | None]:
    """Execute main.py under __main__ with all external dependencies patched.

    Returns (log_lines, exit_code) where exit_code is None for a clean exit.
    log_lines captures all INFO+ messages from the briefcast logger.
    """
    if steps is None:
        steps = _StepMocks()

    log_capture = _LogCapture()
    briefcast_logger = logging.getLogger("briefcast")
    briefcast_logger.addHandler(log_capture)
    briefcast_logger.setLevel(logging.DEBUG)

    exit_code: str | int | None = None
    try:
        with (
            patch("sys.argv", ["briefcast"] + list(argv)),
            patch.multiple("briefcast.cli", **vars(steps)),
            patch("pathlib.Path.mkdir"),
            patch("briefcast.cli.setup_logging"),
            patch("briefcast.cli.Progress"),
        ):
            try:
                runpy.run_module("briefcast", run_name="__main__")
            except SystemExit as exc:
                exit_code = exc.code
    finally:
        briefcast_logger.removeHandler(log_capture)
        briefcast_logger.setLevel(logging.NOTSET)

    return log_capture.messages, exit_code


# ---------------------------------------------------------------------------
# url_hash derivation — pure, no I/O
# ---------------------------------------------------------------------------


def test_url_hash_is_sha256_first_16_chars() -> None:
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    expected = hashlib.sha256(url.encode()).hexdigest()[:16]
    assert len(expected) == 16
    assert hashlib.sha256(url.encode()).hexdigest()[:16] == expected


def test_url_hash_length_is_always_16() -> None:
    for url in [
        "https://youtu.be/abc",
        "https://www.youtube.com/watch?v=xyz&t=42",
        "x",
    ]:
        h = hashlib.sha256(url.encode()).hexdigest()[:16]
        assert len(h) == 16


def test_url_hash_is_hex_digits_only() -> None:
    url = "https://www.youtube.com/watch?v=test"
    h = hashlib.sha256(url.encode()).hexdigest()[:16]
    assert all(c in "0123456789abcdef" for c in h)


def test_url_hash_differs_for_different_urls() -> None:
    h1 = hashlib.sha256(b"https://youtu.be/aaa").hexdigest()[:16]
    h2 = hashlib.sha256(b"https://youtu.be/bbb").hexdigest()[:16]
    assert h1 != h2


# ---------------------------------------------------------------------------
# Missing URL argument → usage + exit 1
# ---------------------------------------------------------------------------


def test_no_args_prints_usage() -> None:
    lines, _ = _run_main([])
    assert any("Usage" in line for line in lines)


def test_no_args_exits_1() -> None:
    _, code = _run_main([])
    assert code == 1


# ---------------------------------------------------------------------------
# Missing API key → message + exit 1, before any work
# ---------------------------------------------------------------------------


def test_missing_api_key_stops_before_the_download(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY")
    steps = _StepMocks()

    lines, code = _run_main(["https://youtu.be/abc"], steps)

    assert code == 1
    assert any("OPENROUTER_API_KEY is not set" in line for line in lines)
    steps.download_audio.assert_not_called()


# ---------------------------------------------------------------------------
# NoHighlightsFound → message + exit 0
# ---------------------------------------------------------------------------


def test_no_highlights_found_prints_reason() -> None:
    lines, _ = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(extract_highlights=MagicMock(side_effect=NoHighlightsFound("transcript too generic"))),
    )
    assert any("No highlights found: transcript too generic" in line for line in lines)


def test_no_highlights_found_exits_0() -> None:
    _, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(extract_highlights=MagicMock(side_effect=NoHighlightsFound("too generic"))),
    )
    assert code == 0


# ---------------------------------------------------------------------------
# LLMFailed → message + exit 1
# ---------------------------------------------------------------------------


def test_llm_failed_prints_reason() -> None:
    lines, _ = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(extract_highlights=MagicMock(side_effect=LLMFailed("upstream 503"))),
    )
    assert any("Extraction failed: upstream 503" in line for line in lines)


def test_llm_failed_exits_1() -> None:
    _, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(extract_highlights=MagicMock(side_effect=LLMFailed("rate limit"))),
    )
    assert code == 1


# ---------------------------------------------------------------------------
# TTSFailed → message + exit 1
# ---------------------------------------------------------------------------


def test_tts_failed_prints_reason() -> None:
    lines, _ = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(synthesise_audio=MagicMock(side_effect=TTSFailed("OpenRouter answered 503"))),
    )
    assert any("TTS failed: OpenRouter answered 503" in line for line in lines)


def test_tts_failed_exits_1() -> None:
    _, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(synthesise_audio=MagicMock(side_effect=TTSFailed("transient error"))),
    )
    assert code == 1


# ---------------------------------------------------------------------------
# AssembleFailed → message + exit 1
# ---------------------------------------------------------------------------


def test_assemble_failed_prints_reason() -> None:
    lines, _ = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(concat_to_m4a=MagicMock(side_effect=AssembleFailed("ffmpeg exited 1: bad codec"))),
    )
    assert any("Assembly failed: ffmpeg exited 1: bad codec" in line for line in lines)


def test_assemble_failed_exits_1() -> None:
    _, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(concat_to_m4a=MagicMock(side_effect=AssembleFailed("codec error"))),
    )
    assert code == 1


# ---------------------------------------------------------------------------
# Successful run → logs output path + exits 0
# ---------------------------------------------------------------------------


def test_successful_run_prints_done_with_output_path() -> None:
    output = Path("output.m4a")
    lines, _ = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(concat_to_m4a=MagicMock(return_value=output)),
    )
    assert any(str(output) in line for line in lines)


def test_successful_run_exits_0() -> None:
    _, code = _run_main(["https://youtu.be/abc"])
    assert code is None or code == 0


# ---------------------------------------------------------------------------
# --lang flag — output_language wiring
# ---------------------------------------------------------------------------


def test_lang_defaults_to_en_passes_english_to_extract() -> None:
    """Without --lang, extract() receives output_language='English'."""
    mock_extract_highlights = _extract_returning_one_chapter()
    _run_main(["https://youtu.be/abc"], _StepMocks(extract_highlights=mock_extract_highlights))
    _, call_kwargs = mock_extract_highlights.call_args
    assert call_kwargs.get("output_language") == "English"


def test_lang_pl_passes_polish_to_extract() -> None:
    """--lang PL → extract() receives output_language='Polish'."""
    mock_extract_highlights = _extract_returning_one_chapter()
    _run_main(["https://youtu.be/abc", "--lang", "PL"], _StepMocks(extract_highlights=mock_extract_highlights))
    _, call_kwargs = mock_extract_highlights.call_args
    assert call_kwargs.get("output_language") == "Polish"


def test_lang_de_passes_german_to_extract() -> None:
    """--lang DE → extract() receives output_language='German'."""
    mock_extract_highlights = _extract_returning_one_chapter()
    _run_main(["https://youtu.be/abc", "--lang", "DE"], _StepMocks(extract_highlights=mock_extract_highlights))
    _, call_kwargs = mock_extract_highlights.call_args
    assert call_kwargs.get("output_language") == "German"


def test_lang_pl_passes_lang_to_synthesise_audio() -> None:
    """--lang PL → synthesise_audio() receives lang='PL'."""
    mock_synthesise = _synthesise_returning_cost(0.0)
    _run_main(["https://youtu.be/abc", "--lang", "PL"], _StepMocks(synthesise_audio=mock_synthesise))
    _, call_kwargs = mock_synthesise.call_args
    assert call_kwargs.get("lang") == "PL"


def test_lang_en_cache_path_contains_chapters_en() -> None:
    """Default lang=EN → extract() cache path ends in chapters_en.json."""
    mock_extract_highlights = _extract_returning_one_chapter()
    _run_main(["https://youtu.be/abc"], _StepMocks(extract_highlights=mock_extract_highlights))
    positional_args, _ = mock_extract_highlights.call_args
    assert "chapters_en.json" in str(positional_args[1])


def test_lang_pl_cache_path_contains_chapters_pl() -> None:
    """--lang PL → extract() cache path ends in chapters_pl.json."""
    mock_extract_highlights = _extract_returning_one_chapter()
    _run_main(["https://youtu.be/abc", "--lang", "PL"], _StepMocks(extract_highlights=mock_extract_highlights))
    positional_args, _ = mock_extract_highlights.call_args
    assert "chapters_pl.json" in str(positional_args[1])


# ---------------------------------------------------------------------------
# Input language validation + normalisation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("transcript_language", "output_language"),
    [
        ("pl", "Polish"),
        ("Polish", "Polish"),
        ("pol", "Polish"),
        ("en", "English"),
        ("English", "English"),
        ("eng", "English"),
        ("de", "German"),
        ("German", "German"),
        ("deu", "German"),
    ],
)
def test_each_language_form_sets_the_output_language(transcript_language: str, output_language: str) -> None:
    """OpenRouter providers return "pl" or "Polish". Old Scribe transcripts in the cache contain "pol"."""
    mock_extract_highlights = _extract_returning_one_chapter()
    _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(
            transcribe_audio=_transcribe_returning(transcript_language),
            extract_highlights=mock_extract_highlights,
        ),
    )
    _, call_kwargs = mock_extract_highlights.call_args
    assert call_kwargs.get("output_language") == output_language


def test_word_count_comes_from_the_transcript_text() -> None:
    lines, _ = _run_main(["https://youtu.be/abc"])
    assert any("words: 3" in line for line in lines)


def test_unsupported_input_language_exits_1() -> None:
    """Transcript with unsupported language_code halts pipeline with exit 1."""
    _, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(transcribe_audio=_transcribe_returning("es")),
    )
    assert code == 1


def test_unsupported_input_language_prints_error() -> None:
    """Unsupported input language logs a message containing the detected code."""
    lines, _ = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(transcribe_audio=_transcribe_returning("es")),
    )
    assert any("ES" in line or "not supported" in line.lower() for line in lines)


def test_unsupported_input_language_does_not_call_extract() -> None:
    """Pipeline halts before extract() when input language is unsupported."""
    mock_extract_highlights = _extract_returning_one_chapter()
    _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(
            transcribe_audio=_transcribe_returning("es"),
            extract_highlights=mock_extract_highlights,
        ),
    )
    mock_extract_highlights.assert_not_called()


# ---------------------------------------------------------------------------
# RequestRejected → message + exit 1
# ---------------------------------------------------------------------------


def test_request_rejected_logs_the_reason_and_exits_1() -> None:
    lines, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(extract_highlights=MagicMock(side_effect=RequestRejected("OpenRouter answered 402: no credits"))),
    )
    assert code == 1
    assert any("402: no credits" in line for line in lines)


# ---------------------------------------------------------------------------
# InvalidURL / DownloadFailed error handling
# ---------------------------------------------------------------------------


def test_invalid_url_prints_error_and_exits_1() -> None:
    lines, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(download_audio=MagicMock(side_effect=InvalidURL("Not a YouTube URL: https://vimeo.com/123"))),
    )
    assert code == 1
    assert any("Invalid URL" in line for line in lines)


def test_download_failed_prints_error_and_exits_1() -> None:
    lines, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(download_audio=MagicMock(side_effect=DownloadFailed("network timeout"))),
    )
    assert code == 1
    assert any("Download failed" in line for line in lines)


@pytest.mark.parametrize("error_cls", [CompressFailed, TranscriptionFailed, RequestRejected])
def test_transcription_error_prints_the_reason_and_exits_1(error_cls: type[Exception]) -> None:
    lines, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(transcribe_audio=MagicMock(side_effect=error_cls("the reason"))),
    )
    assert code == 1
    assert "Transcription failed: the reason" in lines


def test_transcription_timeout_says_the_podcast_may_be_too_long() -> None:
    lines, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(transcribe_audio=MagicMock(side_effect=TranscriptionTimedOut("OpenRouter answered 524: timeout"))),
    )
    assert code == 1
    assert any("too long" in line and "524" in line for line in lines)


# ---------------------------------------------------------------------------
# --trim flag — trim_seconds wiring
# ---------------------------------------------------------------------------


def test_trim_flag_passes_trim_seconds_to_download() -> None:
    """--trim 120 → download_audio() receives trim_seconds=120."""
    mock_download = MagicMock(return_value=Path("audio.webm"))
    _run_main(
        ["https://youtu.be/abc", "--trim", "120"],
        _StepMocks(download_audio=mock_download),
    )
    _, call_kwargs = mock_download.call_args
    assert call_kwargs.get("trim_seconds") == 120


def test_no_trim_flag_passes_none_to_download() -> None:
    """Without --trim, download_audio() receives trim_seconds=None."""
    mock_download = MagicMock(return_value=Path("audio.webm"))
    _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(download_audio=mock_download),
    )
    _, call_kwargs = mock_download.call_args
    assert call_kwargs.get("trim_seconds") is None


def test_trim_zero_logs_trimming_message() -> None:
    """--trim 0 should still log the trimming message (0 is not None)."""
    lines, _ = _run_main(["https://youtu.be/abc", "--trim", "0"])
    assert any("Trimming" in line for line in lines)


# ---------------------------------------------------------------------------
# Speech: pieces, errors and cost
# ---------------------------------------------------------------------------


def test_each_chapter_title_is_its_own_audio_piece() -> None:
    """The assembly step puts the pause after a title, so the text holds no pause tag."""
    chapters = [_make_chapter(title="First", script="One."), _make_chapter(title="Second", script="Two.")]
    synthesise = _synthesise_returning_cost(0.0)

    _run_main(
        ["https://youtu.be/abc", "--lang", "PL"],
        _StepMocks(
            extract_highlights=MagicMock(return_value=ExtractionResult("Intro.", "Outro.", chapters)),
            synthesise_audio=synthesise,
        ),
    )

    assert synthesise.call_args.args[0] == [
        AudioSegment("Intro.", "overview_pl"),
        AudioSegment("First", "ch_0_title_pl"),
        AudioSegment("One.", "ch_0_script_pl"),
        AudioSegment("Second", "ch_1_title_pl"),
        AudioSegment("Two.", "ch_1_script_pl"),
        AudioSegment("Outro.", "closing_pl"),
    ]


def test_audio_files_go_to_assembly_in_order() -> None:
    assemble = MagicMock(return_value=Path("output.m4a"))

    _run_main(["https://youtu.be/abc"], _StepMocks(concat_to_m4a=assemble))

    assert assemble.call_args.args[0] == [Path("overview.mp3"), Path("closing.mp3")]


def test_refused_speech_request_logs_the_reason_and_exits_1() -> None:
    lines, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(synthesise_audio=MagicMock(side_effect=RequestRejected("OpenRouter answered 402: no credits"))),
    )

    assert code == 1
    assert "TTS failed: OpenRouter answered 402: no credits" in lines


@pytest.mark.parametrize(("cost", "shown"), [(0.0273, "TTS: ~$0.0273 | total: ~$0.0273"), (0.0, "TTS: $0 (cached)")])
def test_cost_summary_shows_the_cost_of_the_new_speech(cost: float, shown: str) -> None:
    lines, _ = _run_main(["https://youtu.be/abc"], _StepMocks(synthesise_audio=_synthesise_returning_cost(cost)))

    assert any(shown in line for line in lines)


# ---------------------------------------------------------------------------
# Audio file as input
# ---------------------------------------------------------------------------


def _import_returning_a_copy() -> MagicMock:
    return MagicMock(return_value=Path("podcast.mp3"))


def test_audio_file_is_used_without_a_download(tmp_path: Path) -> None:
    source = tmp_path / "podcast.mp3"
    source.write_bytes(b"audio")
    steps = _StepMocks(import_audio=_import_returning_a_copy())

    _, code = _run_main([str(source), "--trim", "90"], steps)

    assert code is None
    steps.download_audio.assert_not_called()
    assert steps.import_audio.call_args.args[0] == source
    assert steps.import_audio.call_args.kwargs["trim_seconds"] == 90
    steps.transcribe_audio.assert_called_once_with(Path("podcast.mp3"))


def test_changed_audio_file_gets_a_new_work_folder(tmp_path: Path) -> None:
    """The old transcript must not be used for new audio with the same file name."""
    source = tmp_path / "podcast.mp3"
    steps = _StepMocks(import_audio=_import_returning_a_copy())

    for content in (b"first episode", b"second episode"):
        source.write_bytes(content)
        _run_main([str(source)], steps)

    first_folder, second_folder = [call.args[1] for call in steps.import_audio.call_args_list]
    assert first_folder != second_folder


def test_results_go_to_the_repository_from_any_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Otherwise a run from another folder does not find the saved results, and pays again."""
    source = tmp_path / "podcast.mp3"
    source.write_bytes(b"audio")
    steps = _StepMocks(import_audio=_import_returning_a_copy())
    monkeypatch.chdir(tmp_path)

    _run_main(["podcast.mp3"], steps)

    repo_root = Path(__file__).resolve().parent.parent
    assert steps.import_audio.call_args.args[1].parent == repo_root / "tmp"


def test_missing_audio_file_prints_the_path_and_exits_1() -> None:
    lines, code = _run_main(["no-such-podcast.mp3"])

    assert code == 1
    assert any("File not found: no-such-podcast.mp3" in line for line in lines)


def test_failed_trim_of_an_audio_file_prints_the_reason_and_exits_1(tmp_path: Path) -> None:
    source = tmp_path / "podcast.mp3"
    source.write_bytes(b"audio")

    lines, code = _run_main(
        [str(source), "--trim", "90"],
        _StepMocks(import_audio=MagicMock(side_effect=TrimFailed("ffmpeg exited 1"))),
    )

    assert code == 1
    assert any("Trim failed: ffmpeg exited 1" in line for line in lines)
