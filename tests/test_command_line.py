"""Tests for what the user sees on the command line: the help, a new run, a saved run and a failed step.

The real pipeline runs against a fake OpenRouter server and a fake ffmpeg.
"""

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from briefcast.cli import app
from tests.fake_openrouter import FakeOpenRouter

_SUMMARY = {
    "overview": "The overview.",
    "closing": "The closing.",
    "chapters": [{"reasoning": "r", "quotes": ["q"], "title": "The title", "script": "The script."}],
}


def _run(*args: str) -> Result:
    return CliRunner().invoke(app, args, prog_name="briefcast")


def _without_times(output: str) -> str:
    """The time of a step differs in each run."""
    return re.sub(r" +\d+ s$", "", output, flags=re.MULTILINE)


@pytest.fixture
def podcast(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An audio file in the current folder. The saved results go to the folder `tmp` next to it."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("briefcast.cli.RESULTS_DIR", tmp_path / "tmp")
    path = tmp_path / "moon-maps.mp3"
    path.write_bytes(b"audio")
    return path


@pytest.fixture(autouse=True)
def fake_ffmpeg(monkeypatch: pytest.MonkeyPatch) -> None:
    """ffmpeg writes its result to the path in the last argument."""

    def run(cmd: list[str], **_options: object) -> subprocess.CompletedProcess[str]:
        Path(cmd[-1]).write_bytes(b"new audio")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    monkeypatch.setattr("briefcast.tools.ffmpeg.subprocess.run", run)


@pytest.fixture
def answer_a_new_run(openrouter: FakeOpenRouter) -> Callable[[], None]:
    def answer() -> None:
        openrouter.answer_transcription("some words", language="English", cost=0.021, duration=1800.0)
        openrouter.answer_chat(json.dumps(_SUMMARY), cost=0.0042)
        openrouter.answer_speech(b"mp3")

    return answer


@pytest.mark.parametrize("args", [[], ["--help"], ["--lang", "PL"], ["--verbose"]])
def test_help_explains_the_source_the_options_the_cost_and_the_saved_results(args: list[str]) -> None:
    help_text = _run(*args).output

    assert help_text.startswith("Usage: briefcast ")
    one_line = " ".join(help_text.split())
    assert "Audio file or YouTube URL" in one_line
    assert "--lang EN|PL|DE Language of the summary. Default: the language of the podcast." in one_line
    assert "--trim SECONDS Use only the start of the podcast, for a cheap test." in one_line
    assert "--verbose Show technical details." in one_line
    assert "\n    briefcast podcast.mp3\n" in help_text
    assert '\n    briefcast "https://www.youtube.com/watch?v=..." --lang PL\n' in help_text
    assert "costs about $0.06. The same file or address reuses saved results." in one_line


@pytest.mark.usefixtures("podcast")
def test_new_run_shows_the_result_and_cost_of_each_step(answer_a_new_run: Callable[[], None]) -> None:
    answer_a_new_run()

    result = _run("moon-maps.mp3", "--lang", "PL")

    assert result.exit_code == 0
    lines = _without_times(result.output).splitlines()
    path = lines.pop()
    assert lines == [
        "moon-maps.mp3 → Polish",
        "",
        "✓ Transcript   English, 30 min    $0.02",
        "✓ Summary      1 chapter          <$0.01",
        "✓ Speech       4 parts            <$0.01",
        "✓ Audio        joined",
        "",
        "Total $0.03",
    ]
    assert Path(path).is_file()
    assert re.fullmatch(r"tmp/[0-9a-f]{16}/output_pl\.m4a", path)


@pytest.mark.usefixtures("podcast")
def test_each_step_shows_its_time(answer_a_new_run: Callable[[], None]) -> None:
    answer_a_new_run()

    step_lines = [line for line in _run("moon-maps.mp3").output.splitlines() if line.startswith("✓")]

    assert len(step_lines) == 4
    assert all(re.search(r" \d+ s$", line) for line in step_lines)


@pytest.mark.usefixtures("podcast")
def test_saved_run_shows_saved_and_costs_nothing(
    answer_a_new_run: Callable[[], None], openrouter: FakeOpenRouter
) -> None:
    answer_a_new_run()
    _run("moon-maps.mp3")
    requests_of_the_first_run = len(openrouter.requests)

    result = _run("moon-maps.mp3")

    assert _without_times(result.output).splitlines()[:-1] == [
        "moon-maps.mp3",
        "",
        "✓ Transcript   English, 30 min    saved",
        "✓ Summary      1 chapter          saved",
        "✓ Speech       4 parts            saved",
        "✓ Audio        joined",
        "",
        "Total $0.00",
    ]
    assert len(openrouter.requests) == requests_of_the_first_run


def test_path_outside_the_current_folder_is_complete_and_unbroken(
    podcast: Path, answer_a_new_run: Callable[[], None], monkeypatch: pytest.MonkeyPatch
) -> None:
    results = podcast.parent / "a-long-folder-name" / ("x" * 100)
    monkeypatch.setattr("briefcast.cli.RESULTS_DIR", results)
    other_folder = podcast.parent / "other"
    other_folder.mkdir()
    monkeypatch.chdir(other_folder)
    answer_a_new_run()

    output = _run(str(podcast)).output

    path = Path(output.splitlines()[-1])
    assert path.is_file()
    assert path.is_relative_to(results)


@pytest.mark.usefixtures("podcast")
def test_output_to_a_file_has_no_colours_or_moving_parts(answer_a_new_run: Callable[[], None]) -> None:
    answer_a_new_run()

    output = _run("moon-maps.mp3").output

    assert "\x1b" not in output
    assert "\r" not in output


# ---------------------------------------------------------------------------
# Failed steps
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("podcast")
def test_failed_step_shows_what_happened_and_what_to_do(openrouter: FakeOpenRouter) -> None:
    openrouter.answer_error(402, "no credits")

    result = _run("moon-maps.mp3")

    assert result.exit_code == 1
    assert result.output.splitlines() == [
        "moon-maps.mp3",
        "",
        "✗ Transcript   OpenRouter answered 402: no credits",
        "  Add credits to your OpenRouter account, then run the same command again.",
    ]


@pytest.mark.usefixtures("podcast")
def test_completed_steps_stay_visible_when_a_later_step_fails(openrouter: FakeOpenRouter) -> None:
    openrouter.answer_transcription("some words", language="English", cost=0.021, duration=1800.0)
    openrouter.answer_error(401, "User not found")

    lines = _run("moon-maps.mp3").output.splitlines()

    assert lines[2].startswith("✓ Transcript   English, 30 min    $0.02")
    assert lines[3:] == [
        "✗ Summary      OpenRouter answered 401: User not found",
        "  Correct OPENROUTER_API_KEY in .env, then run the same command again.",
    ]


@pytest.mark.usefixtures("podcast")
def test_undetected_language_is_shown_as_unknown(openrouter: FakeOpenRouter) -> None:
    openrouter.answer_transcription("", language="", cost=0.021, duration=1800.0)

    lines = _run("moon-maps.mp3").output.splitlines()

    assert lines[2].startswith("✓ Transcript   unknown, 30 min")
    assert lines[3] == "✗ Unsupported input language: unknown"


@pytest.mark.usefixtures("podcast")
@pytest.mark.parametrize("options", [[], ["--lang", "PL"]])
def test_unsupported_language_shows_the_paid_transcript_and_the_reason(
    openrouter: FakeOpenRouter, options: list[str]
) -> None:
    openrouter.answer_transcription("unas palabras", language="Spanish", cost=0.021, duration=1800.0)

    result = _run("moon-maps.mp3", *options)

    assert result.exit_code == 1
    lines = result.output.splitlines()
    assert lines[2].startswith("✓ Transcript   Spanish, 30 min    $0.02")
    assert lines[3:] == [
        "✗ Unsupported input language: Spanish",
        "  Use a podcast in one of these languages: English, Polish, German.",
    ]


@pytest.mark.usefixtures("podcast")
def test_missing_ffmpeg_says_to_install_it(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_ffmpeg(*_args: object, **_options: object) -> None:
        raise FileNotFoundError("ffmpeg")

    monkeypatch.setattr("briefcast.tools.ffmpeg.subprocess.run", no_ffmpeg)

    lines = _run("moon-maps.mp3").output.splitlines()

    assert lines[2].startswith("✗ Transcript   ffmpeg is not installed")
    assert lines[3].startswith("  Install ffmpeg")


# ---------------------------------------------------------------------------
# Technical details
# ---------------------------------------------------------------------------


@pytest.mark.usefixtures("podcast")
def test_verbose_shows_models_token_counts_and_timestamps(answer_a_new_run: Callable[[], None]) -> None:
    answer_a_new_run()

    output = _run("moon-maps.mp3", "--verbose").output

    assert "openai/whisper-large-v3-turbo" in output
    assert "anthropic/claude-haiku-5.5" in output
    assert "microsoft/mai-voice-2.1-flash" in output
    assert "2 words" in " ".join(output.split())
    assert "10 prompt + 5 completion tokens" in " ".join(output.split())
    assert re.search(r"\[\d\d:\d\d:\d\d\]", output)


@pytest.mark.usefixtures("podcast")
def test_warnings_show_without_verbose(openrouter: FakeOpenRouter) -> None:
    openrouter.answer_transcription("some words", language="English", cost=None, duration=1800.0)
    openrouter.answer_chat(json.dumps(_SUMMARY))
    openrouter.answer_speech(b"mp3")

    output = _run("moon-maps.mp3").output

    assert "OpenRouter reported no cost for the transcription" in " ".join(output.split())
    assert "completion tokens" not in output
