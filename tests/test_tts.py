"""Tests for briefcast/tools/tts.py — text-to-speech through the OpenRouter SDK.

The real SDK runs against a fake server (see `openrouter` in conftest.py).
"""

from pathlib import Path

import httpx
import pytest

from briefcast.errors import RequestRejected, TTSFailed
from briefcast.models import AudioSegment
from briefcast.tools.tts import synthesise_audio
from tests.fake_openrouter import FakeOpenRouter

_OVERVIEW = AudioSegment(text="Dzień dobry.", cache_name="overview_pl")
_CLOSING = AudioSegment(text="Do widzenia.", cache_name="closing_pl")


@pytest.fixture(autouse=True)
def no_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("briefcast.retry.time.sleep", lambda _seconds: None)


def test_writes_one_audio_file_per_segment_in_order(openrouter: FakeOpenRouter, tmp_path: Path) -> None:
    openrouter.answer_speech(b"FIRST")
    openrouter.answer_speech(b"SECOND")

    speech = synthesise_audio([_OVERVIEW, _CLOSING], tmp_path, lang="PL")

    assert [path.read_bytes() for path in speech.audio_paths] == [b"FIRST", b"SECOND"]


@pytest.mark.parametrize(
    ("lang", "voice"),
    [
        ("PL", "pl-PL-Grant:MAI-Voice-2.1-Flash"),
        ("EN", "en-US-Grant:MAI-Voice-2.1-Flash"),
        ("DE", "de-DE-Grant:MAI-Voice-2.1-Flash"),
    ],
)
def test_sends_the_plain_text_to_grant_in_the_output_language(
    openrouter: FakeOpenRouter, tmp_path: Path, lang: str, voice: str
) -> None:
    openrouter.answer_speech(b"MP3")

    synthesise_audio([_OVERVIEW], tmp_path, lang=lang)

    assert openrouter.requests == [
        {
            "model": "microsoft/mai-voice-2.1-flash",
            "input": "Dzień dobry.",
            "voice": voice,
            "response_format": "mp3",
        }
    ]


def test_cost_is_the_character_count_times_the_list_price(openrouter: FakeOpenRouter, tmp_path: Path) -> None:
    openrouter.answer_speech(b"MP3")
    segments = [AudioSegment(text="x" * 1500, cache_name="a"), AudioSegment(text="x" * 500, cache_name="b")]

    speech = synthesise_audio(segments, tmp_path, lang="EN")

    assert speech.cost == pytest.approx(0.03)


def test_second_run_reuses_the_audio_and_costs_nothing(openrouter: FakeOpenRouter, tmp_path: Path) -> None:
    openrouter.answer_speech(b"MP3")

    first = synthesise_audio([_OVERVIEW], tmp_path, lang="PL")
    second = synthesise_audio([_OVERVIEW], tmp_path, lang="PL")

    assert second.audio_paths == first.audio_paths
    assert second.cost == 0.0
    assert len(openrouter.requests) == 1


def test_partly_cached_run_counts_only_the_new_audio(openrouter: FakeOpenRouter, tmp_path: Path) -> None:
    openrouter.answer_speech(b"MP3")
    synthesise_audio([_OVERVIEW], tmp_path, lang="PL")
    new_segment = AudioSegment(text="x" * 1000, cache_name="closing_pl")

    speech = synthesise_audio([_OVERVIEW, new_segment], tmp_path, lang="PL")

    assert speech.cost == pytest.approx(0.015)


def test_old_elevenlabs_audio_is_not_reused_and_not_deleted(openrouter: FakeOpenRouter, tmp_path: Path) -> None:
    old_audio = tmp_path / "overview_pl.mp3"
    old_audio.write_bytes(b"OLD VOICE")
    openrouter.answer_speech(b"GRANT")

    speech = synthesise_audio([_OVERVIEW], tmp_path, lang="PL")

    assert speech.audio_paths[0].read_bytes() == b"GRANT"
    assert old_audio.read_bytes() == b"OLD VOICE"


def test_reports_each_segment_when_it_is_done_also_from_the_cache(openrouter: FakeOpenRouter, tmp_path: Path) -> None:
    openrouter.answer_speech(b"MP3")
    synthesise_audio([_OVERVIEW], tmp_path, lang="PL")
    done: list[int] = []

    synthesise_audio([_OVERVIEW, _CLOSING], tmp_path, lang="PL", on_segment_done=done.append)

    assert done == [0, 1]


@pytest.mark.parametrize("status", [429, 503, 504])
def test_temporary_error_is_retried(openrouter: FakeOpenRouter, tmp_path: Path, status: int) -> None:
    openrouter.answer_error(status, "try again")
    openrouter.answer_speech(b"MP3")

    speech = synthesise_audio([_OVERVIEW], tmp_path, lang="PL")

    assert speech.audio_paths[0].read_bytes() == b"MP3"
    assert len(openrouter.requests) == 2


def test_timeout_is_retried(openrouter: FakeOpenRouter, tmp_path: Path) -> None:
    openrouter.answers.append(httpx.ReadTimeout("too slow"))
    openrouter.answer_speech(b"MP3")

    speech = synthesise_audio([_OVERVIEW], tmp_path, lang="PL")

    assert speech.audio_paths[0].read_bytes() == b"MP3"


def test_temporary_error_without_a_body_is_retried(openrouter: FakeOpenRouter, tmp_path: Path) -> None:
    """A gateway can answer without a body, and the SDK then fails while it builds its own error."""
    openrouter.answers.append((502, b""))
    openrouter.answer_speech(b"MP3")

    speech = synthesise_audio([_OVERVIEW], tmp_path, lang="PL")

    assert speech.audio_paths[0].read_bytes() == b"MP3"


def test_gives_up_after_four_attempts_and_leaves_no_file(openrouter: FakeOpenRouter, tmp_path: Path) -> None:
    openrouter.answer_error(503, "provider overloaded")

    with pytest.raises(TTSFailed, match="503"):
        synthesise_audio([_OVERVIEW], tmp_path, lang="PL")

    assert len(openrouter.requests) == 4
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("status", [401, 402])
def test_wrong_key_or_missing_credits_stop_without_a_retry(
    openrouter: FakeOpenRouter, tmp_path: Path, status: int
) -> None:
    openrouter.answer_error(status, "refused")

    with pytest.raises(RequestRejected, match=str(status)):
        synthesise_audio([_OVERVIEW], tmp_path, lang="PL")

    assert len(openrouter.requests) == 1
