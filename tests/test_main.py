"""Tests for how the command wires the pipeline steps and shows their errors.

Each step is replaced by a mock. `test_command_line.py` tests the output of the real pipeline.
"""

from dataclasses import dataclass, field
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from briefcast.cli import app
from briefcast.config import RESULTS_DIR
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
from briefcast.models import AudioSegment, Chapter, DownloadResult, ExtractionResult, SpeechResult, TranscriptionResult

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
    transcript = {"text": "some transcript text", "language_code": language_code, "audio_duration_secs": 1860.0}
    return MagicMock(return_value=TranscriptionResult(data=transcript, cost=0.0))


def _extract_returning_one_chapter() -> MagicMock:
    return MagicMock(return_value=ExtractionResult(overview="o", closing="c", chapters=[_make_chapter()]))


def _synthesise_returning_cost(cost: float) -> MagicMock:
    return MagicMock(return_value=SpeechResult(audio_paths=[Path("overview.mp3"), Path("closing.mp3")], cost=cost))


@dataclass(frozen=True)
class _StepMocks:
    """Replaces each pipeline step that briefcast.cli imports. A default mock makes its step succeed."""

    download_audio: MagicMock = field(default_factory=lambda: _download_returning_audio())
    import_audio: MagicMock = field(default_factory=MagicMock)
    transcribe_audio: MagicMock = field(default_factory=lambda: _transcribe_returning("en"))
    extract_highlights: MagicMock = field(default_factory=_extract_returning_one_chapter)
    synthesise_audio: MagicMock = field(default_factory=lambda: _synthesise_returning_cost(0.0))
    concat_to_m4a: MagicMock = field(default_factory=lambda: MagicMock(return_value=Path("output.m4a")))


def _download_returning_audio() -> MagicMock:
    return MagicMock(return_value=DownloadResult(Path("audio.webm"), saved=False))


@pytest.fixture(autouse=True)
def results_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("briefcast.cli.RESULTS_DIR", tmp_path / "tmp")


def _run_main(argv: list[str], steps: _StepMocks | None = None) -> tuple[list[str], int]:
    """Run the command with each step replaced. Return the printed lines and the exit code."""
    with patch.multiple("briefcast.cli", **vars(steps or _StepMocks())):
        result = CliRunner().invoke(app, argv)
    return result.output.splitlines(), result.exit_code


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
    assert any("– Summary      transcript too generic" in line for line in lines)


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
    assert any("✗ Summary      upstream 503" in line for line in lines)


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
    assert any("✗ Speech       OpenRouter answered 503" in line for line in lines)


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
    assert any("✗ Audio        ffmpeg exited 1: bad codec" in line for line in lines)


def test_assemble_failed_exits_1() -> None:
    _, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(concat_to_m4a=MagicMock(side_effect=AssembleFailed("codec error"))),
    )
    assert code == 1


# ---------------------------------------------------------------------------
# Successful run → exits 0
# ---------------------------------------------------------------------------


def test_successful_run_exits_0() -> None:
    _, code = _run_main(["https://youtu.be/abc"])
    assert code == 0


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


def test_podcast_duration_reaches_the_summary() -> None:
    extract = _extract_returning_one_chapter()

    _run_main(["https://youtu.be/abc"], _StepMocks(extract_highlights=extract))

    assert extract.call_args.kwargs["duration_secs"] == 1860.0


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


def test_unsupported_input_language_exits_1() -> None:
    """Transcript with unsupported language_code halts pipeline with exit 1."""
    _, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(transcribe_audio=_transcribe_returning("es")),
    )
    assert code == 1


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
    assert any("✗ Download     Not a YouTube URL" in line for line in lines)


def test_download_failed_prints_error_and_exits_1() -> None:
    lines, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(download_audio=MagicMock(side_effect=DownloadFailed("network timeout"))),
    )
    assert code == 1
    assert any("✗ Download     network timeout" in line for line in lines)


@pytest.mark.parametrize("error_cls", [CompressFailed, TranscriptionFailed, RequestRejected])
def test_transcription_error_prints_the_reason_and_exits_1(error_cls: type[Exception]) -> None:
    lines, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(transcribe_audio=MagicMock(side_effect=error_cls("the reason"))),
    )
    assert code == 1
    assert "✗ Transcript   the reason" in lines


def test_transcription_timeout_says_the_podcast_may_be_too_long() -> None:
    lines, code = _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(transcribe_audio=MagicMock(side_effect=TranscriptionTimedOut("OpenRouter answered 524: timeout"))),
    )
    assert code == 1
    assert any("524" in line for line in lines)
    assert any("too long" in line for line in lines)


# ---------------------------------------------------------------------------
# --trim flag — trim_seconds wiring
# ---------------------------------------------------------------------------


def test_trim_flag_passes_trim_seconds_to_download() -> None:
    """--trim 120 → download_audio() receives trim_seconds=120."""
    mock_download = _download_returning_audio()
    _run_main(
        ["https://youtu.be/abc", "--trim", "120"],
        _StepMocks(download_audio=mock_download),
    )
    _, call_kwargs = mock_download.call_args
    assert call_kwargs.get("trim_seconds") == 120


def test_no_trim_flag_passes_none_to_download() -> None:
    """Without --trim, download_audio() receives trim_seconds=None."""
    mock_download = _download_returning_audio()
    _run_main(
        ["https://youtu.be/abc"],
        _StepMocks(download_audio=mock_download),
    )
    _, call_kwargs = mock_download.call_args
    assert call_kwargs.get("trim_seconds") is None


def test_trim_shows_in_the_first_line() -> None:
    lines, _ = _run_main(["https://youtu.be/abc", "--trim", "90", "--lang", "PL"])
    assert lines[0] == "https://youtu.be/abc, first 90 s → Polish"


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
    assert "✗ Speech       OpenRouter answered 402: no credits" in lines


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

    assert code == 0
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


def test_results_go_to_the_same_folder_from_any_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Otherwise a run from another folder does not find the saved results, and pays again."""
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "podcast.mp3").write_bytes(b"audio")
    monkeypatch.chdir(tmp_path / "other")
    steps = _StepMocks(import_audio=_import_returning_a_copy())

    _run_main(["podcast.mp3"], steps)

    assert steps.import_audio.call_args.args[1].parent == tmp_path / "tmp"
    assert RESULTS_DIR == Path(__file__).resolve().parent.parent / "tmp"


@pytest.mark.parametrize(("saved", "shown"), [(True, "saved"), (False, "")])
def test_download_shows_its_own_line(saved: bool, shown: str) -> None:
    download = MagicMock(return_value=DownloadResult(Path("audio.webm"), saved=saved))

    lines, _ = _run_main(["https://youtu.be/abc"], _StepMocks(download_audio=download))

    assert lines[2].split() == ["✓", "Download", "from", "YouTube", *shown.split(), "0", "s"]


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
    assert any("✗ Trim         ffmpeg exited 1" in line for line in lines)
