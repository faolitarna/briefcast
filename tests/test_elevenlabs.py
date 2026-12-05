"""Tests for briefcast/tools/elevenlabs.py — synthesise_audio(), transcribe_audio(), check_quota().

All tests mock the ElevenLabs client; no real API calls are made.
"""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from briefcast.errors import QuotaExceeded, TTSFailed
from briefcast.models import AudioSegment

PATCH_CLIENT = "briefcast.tools.elevenlabs._get_client"


def _make_segment(
    text: str = "Some spoken text.",
    cache_name: str = "seg_0_en",
) -> AudioSegment:
    return AudioSegment(text=text, cache_name=cache_name)


def _make_client(audio_bytes: bytes = b"MP3DATA") -> MagicMock:
    """Build a mock ElevenLabs client whose TTS convert() returns audio bytes."""
    client = MagicMock()
    client.text_to_speech.convert.return_value = iter([audio_bytes])
    return client


def _call_synthesise(
    client: MagicMock,
    tmp_path: Path,
    segments: list[AudioSegment] | None = None,
    lang: str = "EN",
) -> list[Path]:
    """Helper — call synthesise_audio with mocked client and sensible defaults."""
    from briefcast.tools.elevenlabs import synthesise_audio

    if segments is None:
        segments = [_make_segment()]
    with patch(PATCH_CLIENT, return_value=client):
        return synthesise_audio(segments, tmp_path, lang=lang)


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


def test_synthesise_audio_returns_one_path_per_segment(tmp_path: Path) -> None:
    """synthesise_audio() returns one Path per segment."""
    segments = [_make_segment(cache_name="alpha"), _make_segment(cache_name="beta")]
    client = _make_client()

    paths = _call_synthesise(client, tmp_path, segments=segments)

    assert len(paths) == 2
    assert paths[0] == tmp_path / "alpha.mp3"
    assert paths[1] == tmp_path / "beta.mp3"


def test_synthesise_audio_writes_audio_bytes_to_file(tmp_path: Path) -> None:
    """Bytes from ElevenLabs client are written to mp3 files."""
    client = _make_client(audio_bytes=b"FAKEMP3")

    paths = _call_synthesise(client, tmp_path)

    assert paths[0].read_bytes() == b"FAKEMP3"


def test_synthesise_audio_wraps_text_in_speak_tags(tmp_path: Path) -> None:
    """TTS text is wrapped in <speak> tags."""
    segment = _make_segment(text="Hello world.")
    client = _make_client()

    _call_synthesise(client, tmp_path, segments=[segment])

    call_kwargs = client.text_to_speech.convert.call_args
    text_arg = call_kwargs.kwargs.get("text") or call_kwargs.args[0]
    assert text_arg == "<speak>Hello world.</speak>"


def test_synthesise_audio_preserves_ssml_in_text(tmp_path: Path) -> None:
    """SSML content like <break> inside segment text is preserved."""
    segment = _make_segment(text='My Title<break time="1.5s"/>My script body.')
    client = _make_client()

    _call_synthesise(client, tmp_path, segments=[segment])

    call_kwargs = client.text_to_speech.convert.call_args
    text_arg = call_kwargs.kwargs.get("text") or call_kwargs.args[0]
    assert text_arg == '<speak>My Title<break time="1.5s"/>My script body.</speak>'


def test_synthesise_audio_uses_correct_voice_and_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """EN voice ID and model ID match configured constants (env var cleared to test fallback)."""
    from briefcast.tools.elevenlabs import _DEFAULT_VOICE_IDS, _TTS_MODEL_ID

    monkeypatch.delenv("ELEVENLABS_VOICE_EN", raising=False)
    client = _make_client()

    _call_synthesise(client, tmp_path, lang="EN")

    call_kwargs = client.text_to_speech.convert.call_args.kwargs
    assert call_kwargs["voice_id"] == _DEFAULT_VOICE_IDS["EN"]
    assert call_kwargs["model_id"] == _TTS_MODEL_ID


def test_synthesise_audio_uses_correct_output_format(tmp_path: Path) -> None:
    """output_format must be mp3_44100_128 to guarantee audio quality."""
    client = _make_client()

    _call_synthesise(client, tmp_path)

    call_kwargs = client.text_to_speech.convert.call_args.kwargs
    assert call_kwargs["output_format"] == "mp3_44100_128"


# ---------------------------------------------------------------------------
# Cache hit
# ---------------------------------------------------------------------------


def test_synthesise_audio_skips_api_when_cache_exists(tmp_path: Path) -> None:
    """If cache file already exists, the ElevenLabs API is not called."""
    cache_file = tmp_path / "seg_0_en.mp3"
    cache_file.write_bytes(b"CACHED")
    client = _make_client()

    paths = _call_synthesise(client, tmp_path)

    client.text_to_speech.convert.assert_not_called()
    assert paths[0] == cache_file


def test_synthesise_audio_partial_cache_only_calls_api_for_missing(tmp_path: Path) -> None:
    """With 2 segments where first is cached, only second triggers an API call."""
    (tmp_path / "alpha.mp3").write_bytes(b"CACHED")
    client = _make_client()
    segments = [_make_segment(cache_name="alpha"), _make_segment(cache_name="beta")]

    _call_synthesise(client, tmp_path, segments=segments)

    assert client.text_to_speech.convert.call_count == 1


# ---------------------------------------------------------------------------
# Char limit validation
# ---------------------------------------------------------------------------


def test_synthesise_audio_raises_tts_failed_when_spoken_chars_exceed_2500(tmp_path: Path) -> None:
    """If spoken chars > 2500, TTSFailed raised before any API call."""
    segment = _make_segment(text="x" * 2501)
    client = _make_client()

    with pytest.raises(TTSFailed, match="2500"):
        _call_synthesise(client, tmp_path, segments=[segment])

    client.text_to_speech.convert.assert_not_called()


def test_synthesise_audio_allows_spoken_chars_exactly_2500(tmp_path: Path) -> None:
    """Exactly 2500 spoken chars is accepted."""
    segment = _make_segment(text="x" * 2500)
    client = _make_client()

    paths = _call_synthesise(client, tmp_path, segments=[segment])

    assert len(paths) == 1


def test_synthesise_audio_excludes_ssml_tags_from_char_count(tmp_path: Path) -> None:
    """SSML tags are not counted toward the 2500 char limit."""
    # 2500 spoken chars + SSML break tag = over 2500 total but under 2500 spoken
    segment = _make_segment(text='x' * 2500 + '<break time="1.5s"/>')
    client = _make_client()

    paths = _call_synthesise(client, tmp_path, segments=[segment])

    assert len(paths) == 1


# ---------------------------------------------------------------------------
# Retry on transient API error
# ---------------------------------------------------------------------------


def test_synthesise_audio_retries_on_api_error_and_raises_tts_failed(tmp_path: Path) -> None:
    """Transient ApiError causes retries; after 4 attempts total, TTSFailed is raised."""
    from elevenlabs.core import ApiError

    client = MagicMock()
    client.text_to_speech.convert.side_effect = ApiError(status_code=500, body="server error")

    with patch(PATCH_CLIENT, return_value=client):
        with patch("briefcast.retry.time.sleep"):
            with pytest.raises(TTSFailed):
                _call_synthesise(client, tmp_path)

    assert client.text_to_speech.convert.call_count == 4  # 1 + 3 retries


def test_synthesise_audio_raises_quota_exceeded_on_quota_error(tmp_path: Path) -> None:
    """A quota_exceeded ApiError raises QuotaExceeded immediately (non-retryable)."""
    from elevenlabs.core import ApiError

    quota_error = ApiError(status_code=401, body={"detail": {"status": "quota_exceeded"}})
    client = MagicMock()
    client.text_to_speech.convert.side_effect = quota_error

    with patch(PATCH_CLIENT, return_value=client):
        with pytest.raises(QuotaExceeded):
            _call_synthesise(client, tmp_path)

    assert client.text_to_speech.convert.call_count == 1  # no retry


def test_synthesise_audio_uses_en_voice_by_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """lang='EN' selects the EN fallback voice ID (env var cleared to test fallback)."""
    from briefcast.tools.elevenlabs import _DEFAULT_VOICE_IDS

    monkeypatch.delenv("ELEVENLABS_VOICE_EN", raising=False)
    client = _make_client()

    _call_synthesise(client, tmp_path, lang="EN")

    call_kwargs = client.text_to_speech.convert.call_args.kwargs
    assert call_kwargs["voice_id"] == _DEFAULT_VOICE_IDS["EN"]


def test_synthesise_audio_env_var_overrides_fallback_voice(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """ELEVENLABS_VOICE_PL env var takes precedence over fallback dict."""
    monkeypatch.setenv("ELEVENLABS_VOICE_PL", "custom-pl-voice-id")
    client = _make_client()

    _call_synthesise(client, tmp_path, lang="PL")

    call_kwargs = client.text_to_speech.convert.call_args.kwargs
    assert call_kwargs["voice_id"] == "custom-pl-voice-id"


def test_synthesise_audio_raises_tts_failed_when_no_voice_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """TTSFailed raised (before API call) when no voice ID configured for language."""
    monkeypatch.delenv("ELEVENLABS_VOICE_PL", raising=False)
    client = _make_client()

    with pytest.raises(TTSFailed, match="ELEVENLABS_VOICE_PL"):
        _call_synthesise(client, tmp_path, lang="PL")

    client.text_to_speech.convert.assert_not_called()


# ---------------------------------------------------------------------------
# check_quota
# ---------------------------------------------------------------------------


def test_check_quota_raises_when_insufficient(monkeypatch: pytest.MonkeyPatch) -> None:
    from briefcast.tools.elevenlabs import check_quota

    client = MagicMock()
    client.user.subscription.get.return_value = MagicMock(character_count=9500, character_limit=10000)

    with patch(PATCH_CLIENT, return_value=client):
        with pytest.raises(QuotaExceeded, match="500.*available.*1000.*needed"):
            check_quota(1000)


def test_check_quota_passes_when_sufficient(monkeypatch: pytest.MonkeyPatch) -> None:
    from briefcast.tools.elevenlabs import check_quota

    client = MagicMock()
    client.user.subscription.get.return_value = MagicMock(character_count=5000, character_limit=10000)

    with patch(PATCH_CLIENT, return_value=client):
        check_quota(4000)  # should not raise


def test_check_quota_passes_when_exactly_enough(monkeypatch: pytest.MonkeyPatch) -> None:
    from briefcast.tools.elevenlabs import check_quota

    client = MagicMock()
    client.user.subscription.get.return_value = MagicMock(character_count=5000, character_limit=10000)

    with patch(PATCH_CLIENT, return_value=client):
        check_quota(5000)  # should not raise


def test_check_quota_skips_when_missing_permissions(monkeypatch: pytest.MonkeyPatch) -> None:
    from elevenlabs.core import ApiError

    from briefcast.tools.elevenlabs import check_quota

    client = MagicMock()
    client.user.subscription.get.side_effect = ApiError(status_code=401, body={})

    with patch(PATCH_CLIENT, return_value=client):
        check_quota(99999)  # should not raise — missing user_read permission


# ---------------------------------------------------------------------------
# transcribe_audio()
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


def test_transcribe_audio_returns_cached_data_without_api_call(tmp_path: Path) -> None:
    from briefcast.tools.elevenlabs import transcribe_audio

    audio_file = tmp_path / "audio.webm"
    audio_file.write_bytes(b"AUDIO")
    cache_file = audio_file.with_suffix(".transcript.json")
    cached_data = _make_transcript_result()
    cache_file.write_text(json.dumps(cached_data))

    client = MagicMock()
    with patch(PATCH_CLIENT, return_value=client):
        result = transcribe_audio(audio_file)

    client.speech_to_text.convert.assert_not_called()
    assert result.data["text"] == "Hello world"
    assert result.cost == 0.0


def test_transcribe_audio_calls_api_and_writes_cache(tmp_path: Path) -> None:
    from briefcast.tools.elevenlabs import transcribe_audio

    audio_file = tmp_path / "audio.webm"
    audio_file.write_bytes(b"AUDIO")

    transcript_data = _make_transcript_result()
    client = MagicMock()
    client.speech_to_text.convert.return_value = _make_scribe_response(transcript_data)

    with patch(PATCH_CLIENT, return_value=client):
        result = transcribe_audio(audio_file)

    assert result.data == transcript_data
    cache_file = audio_file.with_suffix(".transcript.json")
    assert cache_file.exists()
    assert json.loads(cache_file.read_text()) == transcript_data


def test_transcribe_audio_retries_on_transient_api_error(tmp_path: Path) -> None:
    from elevenlabs.core import ApiError

    from briefcast.tools.elevenlabs import transcribe_audio

    audio_file = tmp_path / "audio.webm"
    audio_file.write_bytes(b"AUDIO")

    transcript_data = _make_transcript_result()
    client = MagicMock()
    client.speech_to_text.convert.side_effect = [
        ApiError(status_code=500, body="server error"),
        _make_scribe_response(transcript_data),
    ]

    with patch(PATCH_CLIENT, return_value=client):
        with patch("briefcast.retry.time.sleep"):
            result = transcribe_audio(audio_file)

    assert result.data == transcript_data
    assert client.speech_to_text.convert.call_count == 2


def test_transcribe_audio_raises_quota_exceeded_immediately(tmp_path: Path) -> None:
    from elevenlabs.core import ApiError

    from briefcast.tools.elevenlabs import transcribe_audio

    audio_file = tmp_path / "audio.webm"
    audio_file.write_bytes(b"AUDIO")

    quota_error = ApiError(status_code=401, body={"detail": {"status": "quota_exceeded"}})
    client = MagicMock()
    client.speech_to_text.convert.side_effect = quota_error

    with patch(PATCH_CLIENT, return_value=client):
        with pytest.raises(QuotaExceeded):
            transcribe_audio(audio_file)

    assert client.speech_to_text.convert.call_count == 1


# ---------------------------------------------------------------------------
# on_segment_done callback
# ---------------------------------------------------------------------------


def test_synthesise_audio_calls_on_segment_done_for_all_segments(tmp_path: Path) -> None:
    """on_segment_done(i) called once per segment after synthesis."""
    segments = [_make_segment(cache_name="a"), _make_segment(cache_name="b"), _make_segment(cache_name="c")]
    client = _make_client()
    done_calls: list[int] = []

    with patch(PATCH_CLIENT, return_value=client):
        from briefcast.tools.elevenlabs import synthesise_audio

        synthesise_audio(segments, tmp_path, on_segment_done=lambda i: done_calls.append(i))

    assert done_calls == [0, 1, 2]


def test_synthesise_audio_calls_on_segment_done_for_cached_segments(tmp_path: Path) -> None:
    """on_segment_done(i) called even when segment is served from cache."""
    (tmp_path / "seg_0_en.mp3").write_bytes(b"CACHED")
    done_calls: list[int] = []
    client = _make_client()

    with patch(PATCH_CLIENT, return_value=client):
        from briefcast.tools.elevenlabs import synthesise_audio

        synthesise_audio([_make_segment()], tmp_path, on_segment_done=lambda i: done_calls.append(i))

    assert done_calls == [0]


def test_synthesise_audio_works_without_on_segment_done(tmp_path: Path) -> None:
    """on_segment_done defaults to None — no crash when omitted."""
    client = _make_client()

    paths = _call_synthesise(client, tmp_path)

    assert len(paths) == 1
