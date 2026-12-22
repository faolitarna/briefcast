import logging
import os
import re
from collections.abc import Callable, Generator
from contextlib import contextmanager
from pathlib import Path

from elevenlabs import ElevenLabs
from elevenlabs.core import ApiError

from briefcast.errors import QuotaExceeded, TTSFailed
from briefcast.models import AudioSegment
from briefcast.retry import retry_call

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants & config
# ---------------------------------------------------------------------------

_client: ElevenLabs | None = None

# EN has a known-good free-tier voice. PL/DE require user to pick a voice via env var
# because free-tier multilingual voices vary by account.
_DEFAULT_VOICE_IDS: dict[str, str] = {"EN": "Z3R5wn05IrDiVCyEkUrK"}

_TTS_MODEL_ID = "eleven_multilingual_v2"

# ElevenLabs per-request character limit (spoken text only; SSML tags excluded).
_MAX_SPOKEN_CHARS_PER_REQUEST = 2500

_SSML_TAG_PATTERN = re.compile(r"<[^>]+>")


# ---------------------------------------------------------------------------
# Client & internal helpers
# ---------------------------------------------------------------------------


def _get_client() -> ElevenLabs:
    """Lazy init — ensures client is created after load_dotenv() has run."""
    global _client
    if _client is None:
        _client = ElevenLabs(api_key=os.environ["ELEVENLABS_API_KEY"])
    return _client


def _is_quota_exceeded(error: ApiError) -> bool:
    """Distinguish quota exhaustion (non-retryable) from rate limiting (retryable)."""
    body = getattr(error, "body", None)
    if isinstance(body, dict):
        detail = body.get("detail", {})
        if isinstance(detail, dict):
            return detail.get("status") == "quota_exceeded"
    return False


@contextmanager
def _translate_api_errors(error_cls: type[Exception]) -> Generator[None]:
    """Translate ElevenLabs API errors into domain-specific exceptions.

    Wraps any ElevenLabs API call. Quota exhaustion always raises QuotaExceeded
    (non-retryable). Other API errors and network issues raise error_cls (retryable).

    Usage:
        with _translate_api_errors(TTSFailed):
            audio = client.text_to_speech.convert(...)
    """
    try:
        yield
    except ApiError as e:
        if _is_quota_exceeded(e):
            raise QuotaExceeded(str(e)) from e
        raise error_cls(str(e)) from e
    except (ConnectionError, TimeoutError) as e:
        raise error_cls(str(e)) from e


def _resolve_voice_id(lang: str) -> str:
    voice_id = os.environ.get(f"ELEVENLABS_VOICE_{lang}") or _DEFAULT_VOICE_IDS.get(lang, "")
    if not voice_id:
        raise TTSFailed(f"No voice ID configured for lang={lang}. Set ELEVENLABS_VOICE_{lang} env var.")
    return voice_id


def _synthesise_text_to_cached_mp3(
    text: str,
    cache_path: Path,
    voice_id: str,
    label: str,
) -> None:
    """Synthesise text to MP3, using cache if available. Validates char limit."""
    if cache_path.exists():
        logger.debug("TTS cache hit: %s", cache_path.name)
        return

    spoken_chars = len(_SSML_TAG_PATTERN.sub("", text))
    if spoken_chars > _MAX_SPOKEN_CHARS_PER_REQUEST:
        raise TTSFailed(
            f"{label} is {spoken_chars} spoken chars, exceeds {_MAX_SPOKEN_CHARS_PER_REQUEST} limit"
        )

    logger.debug("TTS synthesising %s (%d chars)", label, spoken_chars)
    _call_tts_api_with_retry(f"<speak>{text}</speak>", cache_path, voice_id)


def _call_tts_api_with_retry(text: str, output_path: Path, voice_id: str) -> None:
    """Call ElevenLabs TTS API and write audio to output_path. Retries transient errors."""
    client = _get_client()

    def _do_call() -> None:
        with _translate_api_errors(TTSFailed):
            audio = client.text_to_speech.convert(
                voice_id=voice_id,
                text=text,
                model_id=_TTS_MODEL_ID,
                output_format="mp3_44100_128",
            )
            output_path.write_bytes(b"".join(audio))

    retry_call(
        _do_call,
        (TTSFailed,),
        on_retry=lambda attempt, wait, exc: logger.warning(
            "TTS retrying in %ds (attempt %d): %s", wait, attempt, exc
        ),
    )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def check_quota(estimated_chars: int) -> None:
    """Raise QuotaExceeded if estimated_chars exceeds remaining ElevenLabs quota."""
    client = _get_client()
    try:
        sub = client.user.subscription.get()
    except ApiError as e:
        if e.status_code == 401:
            logger.warning("API key lacks user_read permission — skipping quota check")
            return
        raise
    remaining = sub.character_limit - sub.character_count
    if estimated_chars > remaining:
        raise QuotaExceeded(f"Insufficient ElevenLabs quota: {remaining} available, {estimated_chars} needed")


def synthesise_audio(
    segments: list[AudioSegment],
    work_dir: Path,
    lang: str = "EN",
    on_segment_done: Callable[[int], None] | None = None,
) -> list[Path]:
    """Synthesise text segments to cached MP3s.

    Each segment's text is wrapped in <speak> tags and synthesised via ElevenLabs TTS.
    Cache files are named {segment.cache_name}.mp3 inside work_dir.

    on_segment_done: called with segment index after each segment is synthesised (or cache-hit).
    """
    # TODO: consider accepting voice_id directly instead of lang
    voice_id = _resolve_voice_id(lang)
    work_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []

    for i, segment in enumerate(segments):
        cache_path = work_dir / f"{segment.cache_name}.mp3"
        _synthesise_text_to_cached_mp3(segment.text, cache_path, voice_id, segment.cache_name)
        paths.append(cache_path)
        if on_segment_done:
            on_segment_done(i)

    return paths
