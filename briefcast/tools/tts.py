import logging
from collections.abc import Callable
from functools import partial
from pathlib import Path

from briefcast.errors import TTSFailed
from briefcast.models import AudioSegment, SpeechResult
from briefcast.retry import retry_call
from briefcast.tools.openrouter import openrouter_client

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# OpenRouter model ID: https://openrouter.ai/microsoft/mai-voice-2.1-flash
_MODEL = "microsoft/mai-voice-2.1-flash"
# List price on the model page, 2026-12-22. OpenRouter returns no cost with the audio.
_USD_PER_1K_CHARS = 0.015
# The owner chose Grant in a listening test (issue #5). The model page lists the voices.
_VOICE_NAME = "Grant"
_LOCALES = {"EN": "en-US", "PL": "pl-PL", "DE": "de-DE"}
_TIMEOUT_SECONDS = 90

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _request_speech(text: str, voice: str) -> bytes:
    """Request the audio once. The caller makes the retries."""
    with openrouter_client(TTSFailed, _TIMEOUT_SECONDS) as client:
        response = client.tts.create_speech(model=_MODEL, input=text, voice=voice, response_format="mp3")
        # The audio arrives while it is read, so read it here, where the client turns errors into briefcast errors.
        return response.read()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def synthesise_audio(
    segments: list[AudioSegment],
    work_dir: Path,
    lang: str,
    on_segment_done: Callable[[int], None] | None = None,
) -> SpeechResult:
    """Make one MP3 file in work_dir per segment, and reuse the files of an earlier run.

    on_segment_done receives the index of each finished segment, also when its file was reused.

    Raises:
        TTSFailed: All attempts for a segment failed.
        RequestRejected: OpenRouter refused the request, for example a wrong key or no credits.
    """
    voice = f"{_LOCALES[lang]}-{_VOICE_NAME}:MAI-Voice-2.1-Flash"
    logger.info("Speech: %d parts, voice %s (%s)", len(segments), voice, _MODEL)
    audio_paths: list[Path] = []
    new_chars = 0

    for i, segment in enumerate(segments):
        # The voice is part of the file name, so that audio from another voice is not reused.
        audio_path = work_dir / f"{segment.cache_name}.{_VOICE_NAME.lower()}.mp3"
        if audio_path.exists():
            logger.debug("TTS cache hit: %s", audio_path.name)
        else:
            logger.debug("TTS synthesising %s (%d chars)", segment.cache_name, len(segment.text))
            audio = retry_call(
                partial(_request_speech, segment.text, voice),
                (TTSFailed,),
                on_retry=lambda attempt, wait, exc: logger.warning(
                    "TTS retrying in %ds (attempt %d): %s", wait, attempt, exc
                ),
            )
            audio_path.write_bytes(audio)
            new_chars += len(segment.text)
        audio_paths.append(audio_path)
        if on_segment_done:
            on_segment_done(i)

    return SpeechResult(audio_paths=audio_paths, cost=new_chars / 1000 * _USD_PER_1K_CHARS, saved=new_chars == 0)
