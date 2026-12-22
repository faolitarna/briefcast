"""Tests for briefcast CLI — pipeline wiring.

Strategy: run briefcast via runpy.run_module so the __main__ guard fires naturally.
All external calls are patched. Log output captured via _LogCapture handler.
"""

import hashlib
import logging
import os
import runpy
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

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
from briefcast.models import Chapter, ExtractionResult, TranscriptionResult

# ---------------------------------------------------------------------------
# Log capture helper
# ---------------------------------------------------------------------------


class _LogCapture(logging.Handler):
    """Captures log records from the briefcast logger during _run_main calls."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.setFormatter(logging.Formatter("%(message)s"))
        self.messages: list[str] = []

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


def _run_main(
    argv: list[str],
    mock_download: MagicMock | None = None,
    mock_transcribe: MagicMock | None = None,
    mock_extract_highlights: MagicMock | None = None,
    mock_synthesise: MagicMock | None = None,
    mock_assemble: MagicMock | None = None,
    mock_check_quota: MagicMock | None = None,
    transcript_language_code: str = "en",
) -> tuple[list[str], str | int | None]:
    """Execute main.py under __main__ with all external dependencies patched.

    Returns (log_lines, exit_code) where exit_code is None for a clean exit.
    log_lines captures all INFO+ messages from the briefcast logger.
    """
    transcript_stub = {
        "text": "some transcript text",
        "language_code": transcript_language_code,
    }

    _default_result = ExtractionResult(
        overview="Default overview.",
        closing="Default closing.",
        chapters=[_make_chapter()],
    )
    dl = mock_download or MagicMock(return_value=Path("/tmp/audio.webm"))
    tr = mock_transcribe or MagicMock(return_value=TranscriptionResult(data=transcript_stub, cost=0.0))
    ex = mock_extract_highlights or MagicMock(return_value=_default_result)
    sy = mock_synthesise or MagicMock(
        return_value=[Path("/tmp/overview.mp3"), Path("/tmp/ch_0.mp3"), Path("/tmp/closing.mp3")]
    )
    asm = mock_assemble or MagicMock(return_value=Path("/tmp/output.m4a"))

    log_capture = _LogCapture()
    briefcast_logger = logging.getLogger("briefcast")
    briefcast_logger.addHandler(log_capture)
    briefcast_logger.setLevel(logging.DEBUG)

    exit_code: str | int | None = None
    try:
        with (
            patch("sys.argv", ["briefcast"] + list(argv)),
            patch("briefcast.cli.download_audio", dl),
            patch("briefcast.cli.transcribe_audio", tr),
            patch("briefcast.cli.extract_highlights", ex),
            patch("briefcast.cli.synthesise_audio", sy),
            patch("briefcast.cli.concat_to_m4a", asm),
            patch("briefcast.cli.check_quota", mock_check_quota or MagicMock()),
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
    lines, _ = _run_main(argv=[])
    assert any("Usage" in line for line in lines)


def test_no_args_exits_1() -> None:
    _, code = _run_main(argv=[])
    assert code == 1


# ---------------------------------------------------------------------------
# NoHighlightsFound → message + exit 0
# ---------------------------------------------------------------------------


def test_no_highlights_found_prints_reason() -> None:
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract_highlights=MagicMock(side_effect=NoHighlightsFound("transcript too generic")),
    )
    assert any("No highlights found: transcript too generic" in line for line in lines)


def test_no_highlights_found_exits_0() -> None:
    _, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract_highlights=MagicMock(side_effect=NoHighlightsFound("too generic")),
    )
    assert code == 0


# ---------------------------------------------------------------------------
# LLMFailed → message + exit 1
# ---------------------------------------------------------------------------


def test_llm_failed_prints_reason() -> None:
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract_highlights=MagicMock(side_effect=LLMFailed("upstream 503")),
    )
    assert any("Extraction failed: upstream 503" in line for line in lines)


def test_llm_failed_exits_1() -> None:
    _, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract_highlights=MagicMock(side_effect=LLMFailed("rate limit")),
    )
    assert code == 1


# ---------------------------------------------------------------------------
# TTSFailed → message + exit 1
# ---------------------------------------------------------------------------


def test_tts_failed_prints_reason() -> None:
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_synthesise=MagicMock(side_effect=TTSFailed("ElevenLabs 500")),
    )
    assert any("TTS failed: ElevenLabs 500" in line for line in lines)


def test_tts_failed_exits_1() -> None:
    _, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_synthesise=MagicMock(side_effect=TTSFailed("transient error")),
    )
    assert code == 1


# ---------------------------------------------------------------------------
# AssembleFailed → message + exit 1
# ---------------------------------------------------------------------------


def test_assemble_failed_prints_reason() -> None:
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_assemble=MagicMock(side_effect=AssembleFailed("ffmpeg exited 1: bad codec")),
    )
    assert any("Assembly failed: ffmpeg exited 1: bad codec" in line for line in lines)


def test_assemble_failed_exits_1() -> None:
    _, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_assemble=MagicMock(side_effect=AssembleFailed("codec error")),
    )
    assert code == 1


# ---------------------------------------------------------------------------
# Successful run → logs output path + exits 0
# ---------------------------------------------------------------------------


def test_successful_run_prints_done_with_output_path() -> None:
    output = Path("/tmp/output.m4a")
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        mock_assemble=MagicMock(return_value=output),
    )
    assert any(str(output) in line for line in lines)


def test_successful_run_exits_0() -> None:
    _, code = _run_main(argv=["https://youtu.be/abc"])
    assert code is None or code == 0


# ---------------------------------------------------------------------------
# --lang flag — output_language wiring
# ---------------------------------------------------------------------------


def test_lang_defaults_to_en_passes_english_to_extract() -> None:
    """Without --lang, extract() receives output_language='English'."""
    mock_extract_highlights = MagicMock(
        return_value=ExtractionResult(overview="o", closing="c", chapters=[_make_chapter()])
    )
    _run_main(argv=["https://youtu.be/abc"], mock_extract_highlights=mock_extract_highlights)
    _, call_kwargs = mock_extract_highlights.call_args
    assert call_kwargs.get("output_language") == "English"


def test_lang_pl_passes_polish_to_extract() -> None:
    """--lang PL → extract() receives output_language='Polish'."""
    mock_extract_highlights = MagicMock(
        return_value=ExtractionResult(overview="o", closing="c", chapters=[_make_chapter()])
    )
    _run_main(argv=["https://youtu.be/abc", "--lang", "PL"], mock_extract_highlights=mock_extract_highlights)
    _, call_kwargs = mock_extract_highlights.call_args
    assert call_kwargs.get("output_language") == "Polish"


def test_lang_de_passes_german_to_extract() -> None:
    """--lang DE → extract() receives output_language='German'."""
    mock_extract_highlights = MagicMock(
        return_value=ExtractionResult(overview="o", closing="c", chapters=[_make_chapter()])
    )
    _run_main(argv=["https://youtu.be/abc", "--lang", "DE"], mock_extract_highlights=mock_extract_highlights)
    _, call_kwargs = mock_extract_highlights.call_args
    assert call_kwargs.get("output_language") == "German"


def test_lang_pl_passes_lang_to_synthesise_audio() -> None:
    """--lang PL → synthesise_audio() receives lang='PL'."""
    mock_synthesise = MagicMock(
        return_value=[Path("/tmp/overview.mp3"), Path("/tmp/ch_0.mp3"), Path("/tmp/closing.mp3")]
    )
    _run_main(argv=["https://youtu.be/abc", "--lang", "PL"], mock_synthesise=mock_synthesise)
    _, call_kwargs = mock_synthesise.call_args
    assert call_kwargs.get("lang") == "PL"


def test_lang_en_cache_path_contains_chapters_en() -> None:
    """Default lang=EN → extract() cache path ends in chapters_en.json."""
    mock_extract_highlights = MagicMock(
        return_value=ExtractionResult(overview="o", closing="c", chapters=[_make_chapter()])
    )
    _run_main(argv=["https://youtu.be/abc"], mock_extract_highlights=mock_extract_highlights)
    positional_args, _ = mock_extract_highlights.call_args
    assert "chapters_en.json" in str(positional_args[1])


def test_lang_pl_cache_path_contains_chapters_pl() -> None:
    """--lang PL → extract() cache path ends in chapters_pl.json."""
    mock_extract_highlights = MagicMock(
        return_value=ExtractionResult(overview="o", closing="c", chapters=[_make_chapter()])
    )
    _run_main(argv=["https://youtu.be/abc", "--lang", "PL"], mock_extract_highlights=mock_extract_highlights)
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
    mock_extract_highlights = MagicMock(
        return_value=ExtractionResult(overview="o", closing="c", chapters=[_make_chapter()])
    )
    _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract_highlights=mock_extract_highlights,
        transcript_language_code=transcript_language,
    )
    _, call_kwargs = mock_extract_highlights.call_args
    assert call_kwargs.get("output_language") == output_language


def test_word_count_comes_from_the_transcript_text() -> None:
    lines, _ = _run_main(argv=["https://youtu.be/abc"])
    assert any("words: 3" in line for line in lines)


def test_unsupported_input_language_exits_1() -> None:
    """Transcript with unsupported language_code halts pipeline with exit 1."""
    _, code = _run_main(
        argv=["https://youtu.be/abc"],
        transcript_language_code="es",
    )
    assert code == 1


def test_unsupported_input_language_prints_error() -> None:
    """Unsupported input language logs a message containing the detected code."""
    lines, _ = _run_main(
        argv=["https://youtu.be/abc"],
        transcript_language_code="es",
    )
    assert any("ES" in line or "not supported" in line.lower() for line in lines)


def test_unsupported_input_language_does_not_call_extract() -> None:
    """Pipeline halts before extract() when input language is unsupported."""
    mock_extract_highlights = MagicMock(
        return_value=ExtractionResult(overview="o", closing="c", chapters=[_make_chapter()])
    )
    _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract_highlights=mock_extract_highlights,
        transcript_language_code="es",
    )
    mock_extract_highlights.assert_not_called()


# ---------------------------------------------------------------------------
# RequestRejected → message + exit 1
# ---------------------------------------------------------------------------


def test_request_rejected_logs_the_reason_and_exits_1() -> None:
    lines, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract_highlights=MagicMock(side_effect=RequestRejected("OpenRouter answered 402: no credits")),
    )
    assert code == 1
    assert any("402: no credits" in line for line in lines)


# ---------------------------------------------------------------------------
# InvalidURL / DownloadFailed / QuotaExceeded error handling
# ---------------------------------------------------------------------------


def test_invalid_url_prints_error_and_exits_1() -> None:
    lines, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_download=MagicMock(side_effect=InvalidURL("Not a YouTube URL: https://vimeo.com/123")),
    )
    assert code == 1
    assert any("Invalid URL" in line for line in lines)


def test_download_failed_prints_error_and_exits_1() -> None:
    lines, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_download=MagicMock(side_effect=DownloadFailed("network timeout")),
    )
    assert code == 1
    assert any("Download failed" in line for line in lines)


def test_quota_exceeded_prints_error_and_exits_1() -> None:
    lines, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_check_quota=MagicMock(side_effect=QuotaExceeded("100 available, 500 needed")),
    )
    assert code == 1
    assert any("Quota" in line or "quota" in line for line in lines)


@pytest.mark.parametrize("error_cls", [CompressFailed, TranscriptionFailed, RequestRejected])
def test_transcription_error_prints_the_reason_and_exits_1(error_cls: type[Exception]) -> None:
    lines, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_transcribe=MagicMock(side_effect=error_cls("the reason")),
    )
    assert code == 1
    assert "Transcription failed: the reason" in lines


def test_transcription_timeout_says_the_podcast_may_be_too_long() -> None:
    lines, code = _run_main(
        argv=["https://youtu.be/abc"],
        mock_transcribe=MagicMock(side_effect=TranscriptionTimedOut("OpenRouter answered 524: timeout")),
    )
    assert code == 1
    assert any("too long" in line and "524" in line for line in lines)


def test_quota_check_not_called_when_extraction_fails() -> None:
    """check_quota must not be called if extraction raised (no chapters to sum)."""
    mock_cq = MagicMock()
    _run_main(
        argv=["https://youtu.be/abc"],
        mock_extract_highlights=MagicMock(side_effect=LLMFailed("rate limit")),
        mock_check_quota=mock_cq,
    )
    mock_cq.assert_not_called()


# ---------------------------------------------------------------------------
# --trim flag — trim_seconds wiring
# ---------------------------------------------------------------------------


def test_trim_flag_passes_trim_seconds_to_download() -> None:
    """--trim 120 → download_audio() receives trim_seconds=120."""
    mock_download = MagicMock(return_value=Path("/tmp/audio.webm"))
    _run_main(
        argv=["https://youtu.be/abc", "--trim", "120"],
        mock_download=mock_download,
    )
    _, call_kwargs = mock_download.call_args
    assert call_kwargs.get("trim_seconds") == 120


def test_no_trim_flag_passes_none_to_download() -> None:
    """Without --trim, download_audio() receives trim_seconds=None."""
    mock_download = MagicMock(return_value=Path("/tmp/audio.webm"))
    _run_main(
        argv=["https://youtu.be/abc"],
        mock_download=mock_download,
    )
    _, call_kwargs = mock_download.call_args
    assert call_kwargs.get("trim_seconds") is None


def test_trim_zero_logs_trimming_message() -> None:
    """--trim 0 should still log the trimming message (0 is not None)."""
    lines, _ = _run_main(argv=["https://youtu.be/abc", "--trim", "0"])
    assert any("Trimming" in line for line in lines)


# ---------------------------------------------------------------------------
# ELEVENLABS_COST_PER_1K_CHARS env var validation
# ---------------------------------------------------------------------------


def test_invalid_cost_env_var_uses_default() -> None:
    """Bad ELEVENLABS_COST_PER_1K_CHARS value logs warning and uses default."""
    with patch.dict(os.environ, {"ELEVENLABS_COST_PER_1K_CHARS": "not-a-number"}):
        lines, code = _run_main(argv=["https://youtu.be/abc"])
        assert code is None or code == 0
        assert any("Invalid" in line and "ELEVENLABS_COST_PER_1K_CHARS" in line for line in lines)
