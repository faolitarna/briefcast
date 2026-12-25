"""Tests for briefcast/tools/transcription.py — transcription through the OpenRouter SDK.

The real SDK runs against a fake server (see `openrouter` in conftest.py), and ffmpeg is replaced by a stub.
"""

import base64
import json
import logging
import subprocess
from pathlib import Path

import httpx
import pytest

from briefcast.errors import RequestRejected, TranscriptionFailed, TranscriptionTimedOut
from briefcast.tools.transcription import transcribe_audio
from tests.fake_openrouter import FakeOpenRouter

_COMPRESSED_AUDIO = b"SMALL MP3"


@pytest.fixture
def podcast(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A downloaded podcast. The ffmpeg stub writes _COMPRESSED_AUDIO to its output path."""

    def fake_ffmpeg(cmd: list[str], **_options: object) -> subprocess.CompletedProcess[str]:
        Path(cmd[-1]).write_bytes(_COMPRESSED_AUDIO)
        return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr("briefcast.tools.ffmpeg.subprocess.run", fake_ffmpeg)
    monkeypatch.setattr("briefcast.retry.time.sleep", lambda _seconds: None)
    path = tmp_path / "podcast.webm"
    path.write_bytes(b"LARGE WEBM")
    return path


def test_returns_the_text_the_language_and_the_cost_openrouter_reports(
    openrouter: FakeOpenRouter, podcast: Path
) -> None:
    openrouter.answer_transcription("Dzień dobry", language="Polish", cost=0.0207)

    result = transcribe_audio(podcast)

    assert result.data["text"] == "Dzień dobry"
    assert result.data["language_code"] == "Polish"
    assert result.cost == 0.0207


def test_sends_the_compressed_audio_to_whisper_on_groq_only(openrouter: FakeOpenRouter, podcast: Path) -> None:
    openrouter.answer_transcription("Dzień dobry")

    transcribe_audio(podcast)

    [request] = openrouter.requests
    assert request["model"] == "openai/whisper-large-v3-turbo"
    assert request["response_format"] == "verbose_json"
    assert request["input_audio"]["format"] == "mp3"
    assert base64.b64decode(request["input_audio"]["data"]) == _COMPRESSED_AUDIO
    assert request["provider"] == {"only": ["groq"]}


def test_second_run_reuses_the_transcript_and_leaves_no_other_file(openrouter: FakeOpenRouter, podcast: Path) -> None:
    openrouter.answer_transcription("Dzień dobry")

    first = transcribe_audio(podcast)
    second = transcribe_audio(podcast)

    assert second.data == first.data
    assert second.cost == 0.0
    assert len(openrouter.requests) == 1
    assert {path.name for path in podcast.parent.iterdir()} == {"podcast.webm", "podcast.transcript.json"}


def test_cost_is_logged_with_the_language_and_the_duration(
    openrouter: FakeOpenRouter, podcast: Path, caplog: pytest.LogCaptureFixture
) -> None:
    openrouter.answer_transcription("Dzień dobry", language="Polish", cost=0.0207)

    with caplog.at_level(logging.INFO, logger="briefcast"):
        transcribe_audio(podcast)

    assert "1860 s of audio, language Polish, $0.0207" in caplog.text


def test_missing_cost_is_logged_and_counted_as_zero(
    openrouter: FakeOpenRouter, podcast: Path, caplog: pytest.LogCaptureFixture
) -> None:
    openrouter.answer_transcription("Dzień dobry", cost=None)

    with caplog.at_level(logging.WARNING, logger="briefcast"):
        result = transcribe_audio(podcast)

    assert result.cost == 0.0
    assert "no cost" in caplog.text


def test_answer_without_a_duration_is_not_saved_and_not_paid_for_again(
    openrouter: FakeOpenRouter, podcast: Path
) -> None:
    """The duration sets the length of the summary, so a saved transcript without it would be useless."""
    openrouter.answer_transcription("Dzień dobry", duration=None)

    with pytest.raises(TranscriptionFailed, match="no duration"):
        transcribe_audio(podcast)

    assert len(openrouter.requests) == 1
    assert not podcast.with_suffix(".transcript.json").exists()


def test_reads_an_old_scribe_transcript_without_a_request(openrouter: FakeOpenRouter, podcast: Path) -> None:
    scribe_transcript = {
        "text": "Dzień dobry",
        "language_code": "pol",
        "audio_duration_secs": 1.2,
        "words": [{"text": "Dzień", "type": "word", "speaker_id": "speaker_0"}],
        "additional_formats": [{"requested_format": "srt", "file_extension": "srt", "content": "1"}],
    }
    podcast.with_suffix(".transcript.json").write_text(json.dumps(scribe_transcript))

    result = transcribe_audio(podcast)

    assert result.data["text"] == "Dzień dobry"
    assert result.data["language_code"] == "pol"
    assert openrouter.requests == []
    assert not podcast.with_suffix(".srt").exists()


@pytest.mark.parametrize(
    "timeout",
    [httpx.ReadTimeout("too slow"), (408, "request timeout"), (504, "gateway timeout"), (524, "provider timeout")],
    ids=["no answer", "408", "504", "524"],
)
def test_timeout_is_not_retried(
    openrouter: FakeOpenRouter, podcast: Path, timeout: Exception | tuple[int, str]
) -> None:
    if isinstance(timeout, Exception):
        openrouter.answers.append(timeout)
    else:
        openrouter.answer_error(*timeout)

    with pytest.raises(TranscriptionTimedOut):
        transcribe_audio(podcast)

    assert len(openrouter.requests) == 1


def test_other_temporary_error_is_retried(openrouter: FakeOpenRouter, podcast: Path) -> None:
    openrouter.answer_error(503, "provider overloaded")
    openrouter.answer_transcription("Dzień dobry")

    assert transcribe_audio(podcast).data["text"] == "Dzień dobry"
    assert len(openrouter.requests) == 2


def test_gives_up_after_four_attempts(openrouter: FakeOpenRouter, podcast: Path) -> None:
    openrouter.answer_error(503, "provider overloaded")

    with pytest.raises(TranscriptionFailed, match="503"):
        transcribe_audio(podcast)

    assert len(openrouter.requests) == 4


def test_missing_credits_stop_without_a_retry(openrouter: FakeOpenRouter, podcast: Path) -> None:
    openrouter.answer_error(402, "no credits")

    with pytest.raises(RequestRejected, match="402"):
        transcribe_audio(podcast)

    assert len(openrouter.requests) == 1
