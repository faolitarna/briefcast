import base64
import json
import logging
import os
import re
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from elevenlabs import ElevenLabs
from elevenlabs.core import ApiError
from elevenlabs.types.export_options import ExportOptions_SegmentedJson, ExportOptions_Srt

from briefcast.errors import QuotaExceeded, TranscriptionFailed, TTSFailed
from briefcast.tools.retry import retry_call

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants & config
# ---------------------------------------------------------------------------

_client: ElevenLabs | None = None

# Scribe v2 (non-realtime) pricing. Override via ELEVENLABS_SCRIBE_COST_PER_HOUR env var.
# Check current rate at elevenlabs.io/pricing/api — see README for details.
_SCRIBE_COST_PER_HOUR_DEFAULT = 0.22

# EN has a known-good free-tier voice. PL/DE require user to pick a voice via env var
# because free-tier multilingual voices vary by account.
_DEFAULT_VOICE_IDS: dict[str, str] = {"EN": "Z3R5wn05IrDiVCyEkUrK"}

_TTS_MODEL_ID = "eleven_multilingual_v2"

# ElevenLabs per-request character limit (spoken text only; SSML tags excluded).
_MAX_SPOKEN_CHARS_PER_REQUEST = 2500

_FORMAT_EXTENSIONS = {
    "srt": ".srt",
    "segmented_json": ".segments.json",
}

_SSML_TAG_PATTERN = re.compile(r"<[^>]+>")


@dataclass
class TranscriptionResult:
    """Result of ElevenLabs Scribe v2 transcription."""

    data: dict
    cost: float


@dataclass
class AudioSegment:
    """A text segment to be synthesised to speech."""

    text: str
    cache_name: str


# ---------------------------------------------------------------------------
# Client & internal helpers
# ---------------------------------------------------------------------------


def _get_client() -> ElevenLabs:
    """Lazy init — ensures client is created after load_dotenv() has run."""
    global _client
    if _client is None:
        _client = ElevenLabs()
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
        with _translate_api_errors(TranscriptionFailed):
            result = client.speech_to_text.convert(...)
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


def _extract_additional_formats(data: dict, transcript_path: Path) -> None:
    """Write additional_formats (SRT, segmented JSON) to separate files."""
    formats = data.get("additional_formats")
    if not formats:
        return

    stem = transcript_path.name.removesuffix(".transcript.json")
    parent = transcript_path.parent

    for fmt in formats:
        ext = _FORMAT_EXTENSIONS.get(fmt.get("requested_format", ""))
        if ext is None:
            continue

        content = fmt.get("content", "")
        if fmt.get("is_base_64_encoded"):
            content = base64.b64decode(content).decode()

        if isinstance(content, (dict, list)):
            content = json.dumps(content, ensure_ascii=False, indent=2)

        (parent / f"{stem}{ext}").write_text(content)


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


def transcribe_audio(audio_path: str | Path) -> TranscriptionResult:
    """Transcribe audio using ElevenLabs Scribe v2.

    Returns TranscriptionResult with word-level timestamps/diarization and estimated cost.
    Caches result to ./tmp/<stem>.transcript.json — reused on re-run.
    """
    cache_path = Path(audio_path).with_suffix(".transcript.json")

    if cache_path.exists():
        data = json.loads(cache_path.read_text())
        _extract_additional_formats(data, cache_path)
        return TranscriptionResult(data=data, cost=0.0)

    client = _get_client()

    def _do_call() -> dict:
        with _translate_api_errors(TranscriptionFailed):
            with open(audio_path, "rb") as f:
                result = client.speech_to_text.convert(
                    file=f,
                    model_id="scribe_v2",
                    timestamps_granularity="word",
                    diarize=True,
                    # TODO: hardcoded formats — consider making configurable if needs vary
                    additional_formats=[ExportOptions_Srt(), ExportOptions_SegmentedJson()],
                )
            return result.model_dump()

    data = retry_call(
        _do_call,
        (TranscriptionFailed,),
        on_retry=lambda attempt, wait, exc: logger.warning(
            "transcribe retrying in %ds (attempt %d): %s", wait, attempt, exc
        ),
    )
    cache_path.write_text(json.dumps(data, ensure_ascii=False))
    _extract_additional_formats(data, cache_path)

    duration_secs = data.get("audio_duration_secs") or 0.0
    scribe_cost_per_hour = float(os.environ.get("ELEVENLABS_SCRIBE_COST_PER_HOUR", _SCRIBE_COST_PER_HOUR_DEFAULT))
    # TODO: cost calculation mixes pricing logic with transcription — consider extracting
    cost = duration_secs / 3600 * scribe_cost_per_hour
    logger.info("Transcription: %.1fs audio, ~$%.4f (Scribe v2 @ $%.2f/hr)", duration_secs, cost, scribe_cost_per_hour)

    return TranscriptionResult(data=data, cost=cost)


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
