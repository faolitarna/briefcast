import base64
import json
import logging
import tempfile
from pathlib import Path

from openrouter.components import STTInlineInputAudio, STTRequestProvider

from briefcast.errors import TranscriptionFailed, TranscriptionTimedOut
from briefcast.models import TranscriptionResult
from briefcast.retry import retry_call
from briefcast.tools.ffmpeg import compress_speech
from briefcast.tools.openrouter import openrouter_client

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# OpenRouter model ID: https://openrouter.ai/openai/whisper-large-v3-turbo
_MODEL = "openai/whisper-large-v3-turbo"
# Without a named provider, OpenRouter can pick DeepInfra, which left out about 9% of the words in a test (issue #4).
_PROVIDER = "groq"
# OpenRouter stops the provider after 60 s, so this leaves time for the upload.
# Source: https://openrouter.ai/docs/guides/overview/multimodal/stt
_TIMEOUT_SECONDS = 120

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _compress_to_base64(audio_path: Path) -> str:
    with tempfile.TemporaryDirectory() as temp_dir:
        compressed_path = Path(temp_dir) / "speech.mp3"
        compress_speech(audio_path, compressed_path)
        return base64.b64encode(compressed_path.read_bytes()).decode()


def _request_transcription(audio_base64: str) -> TranscriptionResult:
    """Send the audio once. The caller makes the retries."""
    with openrouter_client(TranscriptionFailed, _TIMEOUT_SECONDS, timeout_error=TranscriptionTimedOut) as client:
        response = client.stt.create_transcription(
            model=_MODEL,
            input_audio=STTInlineInputAudio(data=audio_base64, format_="mp3"),
            # The default format does not contain the language.
            response_format="verbose_json",
            provider=STTRequestProvider(only=[_PROVIDER]),
        )

    # Transcripts from ElevenLabs Scribe use the same keys, so old cache files stay readable.
    data = {
        "text": response.text,
        "language_code": response.language or "",
        "audio_duration_secs": response.duration,
    }

    cost = response.usage.cost if response.usage else None
    if cost is None:
        logger.warning("OpenRouter reported no cost for the transcription (%s)", _MODEL)
        return TranscriptionResult(data=data, cost=0.0)

    logger.info(
        "Transcription: %.0f s of audio, language %s, $%.4f (%s)",
        response.duration or 0,
        response.language,
        cost,
        _MODEL,
    )
    return TranscriptionResult(data=data, cost=cost)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def transcribe_audio(audio_path: Path) -> TranscriptionResult:
    """Transcribe audio with Whisper through OpenRouter.

    Caches the transcript next to the audio, as <stem>.transcript.json, and reuses it on a re-run.

    Raises:
        CompressFailed: ffmpeg could not prepare the audio.
        TranscriptionFailed: All attempts failed, or the answer has no duration.
        TranscriptionTimedOut: The request took too long. It is not repeated.
        RequestRejected: OpenRouter refused the request, for example a wrong key or no credits.
    """
    cache_path = audio_path.with_suffix(".transcript.json")
    if cache_path.exists():
        return TranscriptionResult(data=json.loads(cache_path.read_text()), cost=0.0, saved=True)

    audio_base64 = _compress_to_base64(audio_path)
    result = retry_call(
        lambda: _request_transcription(audio_base64),
        (TranscriptionFailed,),
        on_retry=lambda attempt, wait, exc: logger.warning(
            "transcribe retrying in %ds (attempt %d): %s", wait, attempt, exc
        ),
    )
    # The summary length needs the duration. This check is after the retries, because each attempt costs money.
    if result.data["audio_duration_secs"] is None:
        raise TranscriptionFailed("OpenRouter returned no duration of the audio")
    cache_path.write_text(json.dumps(result.data, ensure_ascii=False))
    return result
