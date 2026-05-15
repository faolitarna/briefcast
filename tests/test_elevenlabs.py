"""Tests for briefcast/tools/elevenlabs.py — synthesise_chapters(), transcribe(), check_quota().

All tests mock the ElevenLabs client; no real API calls are made.
"""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from briefcast.errors import QuotaExceeded, TranscriptionFailed, TTSFailed
from briefcast.models import Chapter

PATCH_CLIENT = "briefcast.tools.elevenlabs._get_client"


def _make_chapter(
    title: str = "Use the 5-minute rule",
    script: str = "Commit to just five minutes of a task to beat procrastination.",
) -> Chapter:
    return Chapter(title=title, script=script, quotes=[], reasoning="")


def _make_client(audio_bytes: bytes = b"MP3DATA") -> MagicMock:
    """Build a mock ElevenLabs client whose TTS convert() returns audio bytes."""
    client = MagicMock()
    client.text_to_speech.convert.return_value = iter([audio_bytes])
    return client


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_synthesise_chapters_returns_one_path_per_chapter(tmp_path):
    """synthesise_chapters() returns one Path per chapter."""
    from briefcast.tools.elevenlabs import synthesise_chapters

    chapters = [_make_chapter(title="Alpha"), _make_chapter(title="Beta")]
    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        paths = synthesise_chapters(chapters, tmp_path)

    assert len(paths) == 2
    assert paths[0] == tmp_path / "ch_0_en.mp3"
    assert paths[1] == tmp_path / "ch_1_en.mp3"


def test_synthesise_chapters_writes_audio_bytes_to_file(tmp_path):
    """Bytes from ElevenLabs client are written to ch_N_lang.mp3."""
    from briefcast.tools.elevenlabs import synthesise_chapters

    client = _make_client(audio_bytes=b"FAKEMP3")

    with patch(PATCH_CLIENT, return_value=client):
        paths = synthesise_chapters([_make_chapter()], tmp_path)

    assert paths[0].read_bytes() == b"FAKEMP3"


def test_synthesise_chapters_uses_ssml_break_between_title_and_script(tmp_path):
    """TTS text wraps title and script in <speak> with a 1.5s <break> between them."""
    from briefcast.tools.elevenlabs import synthesise_chapters

    chapter = _make_chapter(title="My Title", script="My script body.")
    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        synthesise_chapters([chapter], tmp_path)

    call_kwargs = client.text_to_speech.convert.call_args
    text_arg = call_kwargs.kwargs.get("text") or call_kwargs.args[0]
    assert text_arg == '<speak>My Title<break time="1.5s"/>My script body.</speak>'


def test_synthesise_chapters_uses_correct_voice_and_model(tmp_path, monkeypatch):
    """EN voice ID and model ID match configured constants (env var cleared to test fallback)."""
    from briefcast.tools.elevenlabs import synthesise_chapters, _VOICE_IDS, _TTS_MODEL

    monkeypatch.delenv("ELEVENLABS_VOICE_EN", raising=False)
    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        synthesise_chapters([_make_chapter()], tmp_path, lang="EN")

    call_kwargs = client.text_to_speech.convert.call_args.kwargs
    assert call_kwargs["voice_id"] == _VOICE_IDS["EN"]
    assert call_kwargs["model_id"] == _TTS_MODEL


def test_synthesise_chapters_uses_correct_output_format(tmp_path):
    """output_format must be mp3_44100_128 to guarantee audio quality."""
    from briefcast.tools.elevenlabs import synthesise_chapters

    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        synthesise_chapters([_make_chapter()], tmp_path)

    call_kwargs = client.text_to_speech.convert.call_args.kwargs
    assert call_kwargs["output_format"] == "mp3_44100_128"


# ---------------------------------------------------------------------------
# Cache hit
# ---------------------------------------------------------------------------


def test_synthesise_chapters_skips_api_when_cache_exists(tmp_path):
    """If ch_N_en.mp3 already exists, the ElevenLabs API is not called."""
    from briefcast.tools.elevenlabs import synthesise_chapters

    cache_file = tmp_path / "ch_0_en.mp3"
    cache_file.write_bytes(b"CACHED")
    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        paths = synthesise_chapters([_make_chapter()], tmp_path)

    client.text_to_speech.convert.assert_not_called()
    assert paths[0] == cache_file


def test_synthesise_chapters_partial_cache_only_calls_api_for_missing(tmp_path):
    """With 2 chapters where ch_0 cached, only ch_1 triggers an API call."""
    from briefcast.tools.elevenlabs import synthesise_chapters

    (tmp_path / "ch_0_en.mp3").write_bytes(b"CACHED")
    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        synthesise_chapters([_make_chapter(title="A"), _make_chapter(title="B")], tmp_path)

    assert client.text_to_speech.convert.call_count == 1


# ---------------------------------------------------------------------------
# Char limit validation
# ---------------------------------------------------------------------------


def test_synthesise_chapters_raises_tts_failed_when_spoken_chars_exceed_2500(tmp_path):
    """If title + script spoken chars > 2500, TTSFailed raised before any API call."""
    from briefcast.tools.elevenlabs import synthesise_chapters

    # title=5 chars + script=2496 = 2501 spoken chars
    chapter = _make_chapter(title="Title", script="x" * 2496)
    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        with pytest.raises(TTSFailed, match="2500"):
            synthesise_chapters([chapter], tmp_path)

    client.text_to_speech.convert.assert_not_called()


def test_synthesise_chapters_allows_spoken_chars_exactly_2500(tmp_path):
    """title + script = exactly 2500 spoken chars is accepted."""
    from briefcast.tools.elevenlabs import synthesise_chapters

    # title=1 + script=2499 = 2500
    chapter = _make_chapter(title="T", script="x" * 2499)
    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        paths = synthesise_chapters([chapter], tmp_path)

    assert len(paths) == 1


# ---------------------------------------------------------------------------
# Retry on transient API error
# ---------------------------------------------------------------------------


def test_synthesise_chapters_retries_on_api_error_and_raises_tts_failed(tmp_path):
    """Transient ApiError causes retries; after 4 attempts total, TTSFailed is raised."""
    from briefcast.tools.elevenlabs import synthesise_chapters
    from elevenlabs.core import ApiError

    client = MagicMock()
    client.text_to_speech.convert.side_effect = ApiError(status_code=500, body="server error")

    with patch(PATCH_CLIENT, return_value=client):
        with patch("briefcast.tools.retry.time.sleep"):  # skip real waits
            with pytest.raises(TTSFailed):
                synthesise_chapters([_make_chapter()], tmp_path)

    assert client.text_to_speech.convert.call_count == 4  # 1 + 3 retries


def test_synthesise_chapters_raises_quota_exceeded_on_quota_error(tmp_path):
    """A quota_exceeded ApiError raises QuotaExceeded immediately (non-retryable)."""
    from briefcast.tools.elevenlabs import synthesise_chapters
    from elevenlabs.core import ApiError

    quota_error = ApiError(status_code=401, body={"detail": {"status": "quota_exceeded"}})
    client = MagicMock()
    client.text_to_speech.convert.side_effect = quota_error

    with patch(PATCH_CLIENT, return_value=client):
        with pytest.raises(QuotaExceeded):
            synthesise_chapters([_make_chapter()], tmp_path)

    assert client.text_to_speech.convert.call_count == 1  # no retry


def test_synthesise_chapters_uses_en_voice_by_default(tmp_path, monkeypatch):
    """lang='EN' selects the EN fallback voice ID (env var cleared to test fallback)."""
    from briefcast.tools.elevenlabs import synthesise_chapters, _VOICE_IDS

    monkeypatch.delenv("ELEVENLABS_VOICE_EN", raising=False)
    client = _make_client()
    with patch(PATCH_CLIENT, return_value=client):
        synthesise_chapters([_make_chapter()], tmp_path, lang="EN")

    call_kwargs = client.text_to_speech.convert.call_args.kwargs
    assert call_kwargs["voice_id"] == _VOICE_IDS["EN"]


def test_synthesise_chapters_env_var_overrides_fallback_voice(tmp_path, monkeypatch):
    """ELEVENLABS_VOICE_PL env var takes precedence over fallback dict."""
    from briefcast.tools.elevenlabs import synthesise_chapters

    monkeypatch.setenv("ELEVENLABS_VOICE_PL", "custom-pl-voice-id")
    client = _make_client()
    with patch(PATCH_CLIENT, return_value=client):
        synthesise_chapters([_make_chapter()], tmp_path, lang="PL")

    call_kwargs = client.text_to_speech.convert.call_args.kwargs
    assert call_kwargs["voice_id"] == "custom-pl-voice-id"


def test_synthesise_chapters_raises_tts_failed_when_no_voice_configured(tmp_path, monkeypatch):
    """TTSFailed raised (before API call) when no voice ID configured for language."""
    from briefcast.tools.elevenlabs import synthesise_chapters

    monkeypatch.delenv("ELEVENLABS_VOICE_PL", raising=False)
    client = _make_client()
    with patch(PATCH_CLIENT, return_value=client):
        with pytest.raises(TTSFailed, match="ELEVENLABS_VOICE_PL"):
            synthesise_chapters([_make_chapter()], tmp_path, lang="PL")

    client.text_to_speech.convert.assert_not_called()


# ---------------------------------------------------------------------------
# check_quota
# ---------------------------------------------------------------------------


def test_check_quota_raises_when_insufficient(monkeypatch):
    from briefcast.tools.elevenlabs import check_quota

    client = MagicMock()
    client.user.subscription.get.return_value = MagicMock(
        character_count=9500, character_limit=10000
    )

    with patch(PATCH_CLIENT, return_value=client):
        with pytest.raises(QuotaExceeded, match="500.*available.*1000.*needed"):
            check_quota(1000)


def test_check_quota_passes_when_sufficient(monkeypatch):
    from briefcast.tools.elevenlabs import check_quota

    client = MagicMock()
    client.user.subscription.get.return_value = MagicMock(
        character_count=5000, character_limit=10000
    )

    with patch(PATCH_CLIENT, return_value=client):
        check_quota(4000)  # should not raise


def test_check_quota_passes_when_exactly_enough(monkeypatch):
    from briefcast.tools.elevenlabs import check_quota

    client = MagicMock()
    client.user.subscription.get.return_value = MagicMock(
        character_count=5000, character_limit=10000
    )

    with patch(PATCH_CLIENT, return_value=client):
        check_quota(5000)  # should not raise


def test_check_quota_skips_when_missing_permissions(monkeypatch):
    from elevenlabs.core import ApiError

    from briefcast.tools.elevenlabs import check_quota

    client = MagicMock()
    client.user.subscription.get.side_effect = ApiError(status_code=401, body={})

    with patch(PATCH_CLIENT, return_value=client):
        check_quota(99999)  # should not raise — missing user_read permission


# ---------------------------------------------------------------------------
# transcribe()
# ---------------------------------------------------------------------------


def _make_transcript_result() -> dict:
    return {
        "text": "Hello world",
        "language_code": "en",
        "words": [{"text": "Hello", "type": "word"}, {"text": "world", "type": "word"}],
    }


def _make_scribe_response(data: dict) -> MagicMock:
    response = MagicMock()
    response.model_dump.return_value = data
    return response


def test_transcribe_returns_cached_data_without_api_call(tmp_path):
    from briefcast.tools.elevenlabs import transcribe

    audio_file = tmp_path / "audio.webm"
    audio_file.write_bytes(b"AUDIO")
    cache_file = audio_file.with_suffix(".transcript.json")
    cached_data = _make_transcript_result()
    cache_file.write_text(json.dumps(cached_data))

    client = MagicMock()
    with patch(PATCH_CLIENT, return_value=client):
        result = transcribe(audio_file)

    client.speech_to_text.convert.assert_not_called()
    assert result["text"] == "Hello world"


def test_transcribe_calls_api_and_writes_cache(tmp_path):
    from briefcast.tools.elevenlabs import transcribe

    audio_file = tmp_path / "audio.webm"
    audio_file.write_bytes(b"AUDIO")

    transcript_data = _make_transcript_result()
    client = MagicMock()
    client.speech_to_text.convert.return_value = _make_scribe_response(transcript_data)

    with patch(PATCH_CLIENT, return_value=client):
        result = transcribe(audio_file)

    assert result == transcript_data
    cache_file = audio_file.with_suffix(".transcript.json")
    assert cache_file.exists()
    assert json.loads(cache_file.read_text()) == transcript_data


def test_transcribe_retries_on_transient_api_error(tmp_path):
    from briefcast.tools.elevenlabs import transcribe
    from elevenlabs.core import ApiError

    audio_file = tmp_path / "audio.webm"
    audio_file.write_bytes(b"AUDIO")

    transcript_data = _make_transcript_result()
    client = MagicMock()
    client.speech_to_text.convert.side_effect = [
        ApiError(status_code=500, body="server error"),
        _make_scribe_response(transcript_data),
    ]

    with patch(PATCH_CLIENT, return_value=client):
        with patch("briefcast.tools.retry.time.sleep"):
            result = transcribe(audio_file)

    assert result == transcript_data
    assert client.speech_to_text.convert.call_count == 2


def test_transcribe_raises_quota_exceeded_immediately(tmp_path):
    from briefcast.tools.elevenlabs import transcribe
    from elevenlabs.core import ApiError

    audio_file = tmp_path / "audio.webm"
    audio_file.write_bytes(b"AUDIO")

    quota_error = ApiError(status_code=401, body={"detail": {"status": "quota_exceeded"}})
    client = MagicMock()
    client.speech_to_text.convert.side_effect = quota_error

    with patch(PATCH_CLIENT, return_value=client):
        with pytest.raises(QuotaExceeded):
            transcribe(audio_file)

    assert client.speech_to_text.convert.call_count == 1


# ---------------------------------------------------------------------------
# on_chapter_done callback
# ---------------------------------------------------------------------------


def test_synthesise_chapters_calls_on_chapter_done_after_each_chapter(tmp_path):
    """on_chapter_done(i) called once per chapter after synthesis."""
    from briefcast.tools.elevenlabs import synthesise_chapters

    chapters = [_make_chapter(title="Alpha"), _make_chapter(title="Beta")]
    client = _make_client()
    done_calls: list[int] = []

    with patch(PATCH_CLIENT, return_value=client):
        synthesise_chapters(chapters, tmp_path, on_chapter_done=lambda i: done_calls.append(i))

    assert done_calls == [0, 1]


def test_synthesise_chapters_calls_on_chapter_done_for_cached_chapters(tmp_path):
    """on_chapter_done(i) called even when chapter is served from cache."""
    from briefcast.tools.elevenlabs import synthesise_chapters

    (tmp_path / "ch_0_en.mp3").write_bytes(b"CACHED")
    done_calls: list[int] = []
    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        synthesise_chapters(
            [_make_chapter()], tmp_path, on_chapter_done=lambda i: done_calls.append(i)
        )

    assert done_calls == [0]


def test_synthesise_chapters_works_without_on_chapter_done(tmp_path):
    """on_chapter_done defaults to None — no crash when omitted."""
    from briefcast.tools.elevenlabs import synthesise_chapters

    client = _make_client()
    with patch(PATCH_CLIENT, return_value=client):
        paths = synthesise_chapters([_make_chapter()], tmp_path)

    assert len(paths) == 1
