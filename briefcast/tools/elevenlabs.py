import base64
import json
import logging
import os
from collections.abc import Callable
from pathlib import Path

from elevenlabs import ElevenLabs
from elevenlabs.core import ApiError
from elevenlabs.types.export_options import ExportOptions_SegmentedJson, ExportOptions_Srt

from briefcast.errors import QuotaExceeded, TranscriptionFailed, TTSFailed
from briefcast.models import Chapter
from briefcast.tools.retry import retry_call

logger = logging.getLogger(__name__)

_client: ElevenLabs | None = None
accumulated_transcription_cost: float = 0.0

# Scribe v2 (non-realtime) pricing. Override via ELEVENLABS_SCRIBE_COST_PER_HOUR env var.
# Check current rate at elevenlabs.io/pricing/api — see README for details.
_SCRIBE_COST_PER_HOUR_DEFAULT = 0.22

# EN has a known-good free-tier voice. PL/DE require user to pick a voice via env var
# because free-tier multilingual voices vary by account.
_VOICE_IDS: dict[str, str] = {
    "EN": "Z3R5wn05IrDiVCyEkUrK",
    "PL": "",  # set ELEVENLABS_VOICE_PL env var
    "DE": "",  # set ELEVENLABS_VOICE_DE env var
}
_TTS_MODEL = "eleven_multilingual_v2"
# ElevenLabs per-request character limit (spoken text only; SSML tags excluded).
_MAX_TTS_CHARS = 2500


def _resolve_voice_id(lang: str) -> str:
    voice_id = os.environ.get(f"ELEVENLABS_VOICE_{lang}") or _VOICE_IDS.get(lang, "")
    if not voice_id:
        raise TTSFailed(
            f"No voice ID configured for lang={lang}. "
            f"Set ELEVENLABS_VOICE_{lang} env var."
        )
    return voice_id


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


_FORMAT_EXTENSIONS = {
    "srt": ".srt",
    "segmented_json": ".segments.json",
}


def _extract_additional_formats(data: dict, transcript_path: Path) -> None:
    """Write additional_formats (SRT, segmented JSON) to separate files."""
    formats = data.get("additional_formats")
    if not formats:
        return

    stem = transcript_path.name.removesuffix(".transcript.json")
    parent = transcript_path.parent

    for fmt in formats:
        ext = _FORMAT_EXTENSIONS.get(fmt["requested_format"])
        if ext is None:
            continue

        content = fmt["content"]
        if fmt.get("is_base_64_encoded"):
            content = base64.b64decode(content).decode()

        if isinstance(content, (dict, list)):
            content = json.dumps(content, ensure_ascii=False, indent=2)

        (parent / f"{stem}{ext}").write_text(content)


def transcribe(audio_path: str | Path) -> dict:
    """Transcribe audio using ElevenLabs Scribe v2.

    Returns word-level timestamps and speaker diarization.
    Caches result to ./tmp/<stem>.transcript.json — reused on re-run.
    """
    cache_path = Path(audio_path).with_suffix(".transcript.json")

    if cache_path.exists():
        data = json.loads(cache_path.read_text())
        _extract_additional_formats(data, cache_path)
        return data

    client = _get_client()

    def _guarded_call():
        try:
            with open(audio_path, "rb") as f:
                result = client.speech_to_text.convert(
                    file=f,
                    model_id="scribe_v2",
                    timestamps_granularity="word",
                    diarize=True,
                    additional_formats=[ExportOptions_Srt(), ExportOptions_SegmentedJson()],
                )
            return result.model_dump()
        except ApiError as e:
            if _is_quota_exceeded(e):
                raise QuotaExceeded(str(e)) from e
            raise TranscriptionFailed(str(e)) from e
        except (ConnectionError, TimeoutError) as e:
            raise TranscriptionFailed(str(e)) from e

    data = retry_call(
        _guarded_call,
        (TranscriptionFailed,),
        on_retry=lambda attempt, wait, exc: logger.warning(
            "transcribe retrying in %ds (attempt %d): %s", wait, attempt, exc
        ),
    )
    cache_path.write_text(json.dumps(data, ensure_ascii=False))
    _extract_additional_formats(data, cache_path)

    duration_secs = data.get("audio_duration_secs") or 0.0
    scribe_cost_per_hour = float(os.environ.get("ELEVENLABS_SCRIBE_COST_PER_HOUR", _SCRIBE_COST_PER_HOUR_DEFAULT))
    cost = duration_secs / 3600 * scribe_cost_per_hour
    global accumulated_transcription_cost
    accumulated_transcription_cost += cost
    logger.info("Transcription: %.1fs audio, ~$%.4f (Scribe v2 @ $%.2f/hr)", duration_secs, cost, scribe_cost_per_hour)

    return data


def synthesise_chapters(
    chapters: list[Chapter],
    work_dir: Path,
    lang: str = "EN",
    on_chapter_done: Callable[[int], None] | None = None,
) -> list[Path]:
    """Synthesise each chapter to one MP3. Title and script separated by SSML <break>.

    on_chapter_done: optional callback(chapter_index) called after each chapter (cache hit or fresh).
    """
    voice_id = _resolve_voice_id(lang)
    work_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    lang_lower = lang.lower()
    for i, chapter in enumerate(chapters):
        cache_path = work_dir / f"ch_{i}_{lang_lower}.mp3"
        if cache_path.exists():
            logger.debug("TTS cache hit: %s", cache_path.name)
            paths.append(cache_path)
            if on_chapter_done:
                on_chapter_done(i)
            continue

        spoken_chars = len(chapter.title) + len(chapter.script)
        if spoken_chars > _MAX_TTS_CHARS:
            raise TTSFailed(
                f"Chapter {i} is {spoken_chars} spoken chars, exceeds {_MAX_TTS_CHARS} limit"
            )

        text = f'<speak>{chapter.title}<break time="1.5s"/>{chapter.script}</speak>'
        logger.debug('TTS synthesising %d chars — "%s"', spoken_chars, chapter.title)
        _call_tts(text, cache_path, voice_id)
        logger.debug("TTS done: %s", cache_path.name)
        paths.append(cache_path)
        if on_chapter_done:
            on_chapter_done(i)

    return paths


def synthesise_framing(
    overview: str,
    closing: str,
    work_dir: Path,
    lang: str = "EN",
) -> tuple[Path, Path]:
    """Synthesise overview and closing to MP3s. Cached by lang suffix."""
    voice_id = _resolve_voice_id(lang)
    work_dir.mkdir(parents=True, exist_ok=True)
    lang_lower = lang.lower()

    overview_path = work_dir / f"overview_{lang_lower}.mp3"
    if not overview_path.exists():
        if len(overview) > _MAX_TTS_CHARS:
            raise TTSFailed(f"Overview is {len(overview)} chars, exceeds {_MAX_TTS_CHARS} limit")
        logger.debug("TTS synthesising overview (%d chars)", len(overview))
        _call_tts(f"<speak>{overview}</speak>", overview_path, voice_id)

    closing_path = work_dir / f"closing_{lang_lower}.mp3"
    if not closing_path.exists():
        if len(closing) > _MAX_TTS_CHARS:
            raise TTSFailed(f"Closing is {len(closing)} chars, exceeds {_MAX_TTS_CHARS} limit")
        logger.debug("TTS synthesising closing (%d chars)", len(closing))
        _call_tts(f"<speak>{closing}</speak>", closing_path, voice_id)

    return overview_path, closing_path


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
        raise QuotaExceeded(
            f"Insufficient ElevenLabs quota: {remaining} available, {estimated_chars} needed"
        )


def _call_tts(text: str, output_path: Path, voice_id: str) -> None:
    """Write TTS audio to output_path. Retries transient API errors; raises QuotaExceeded immediately."""
    client = _get_client()

    def _guarded_call():
        try:
            audio = client.text_to_speech.convert(
                voice_id=voice_id,
                text=text,
                model_id=_TTS_MODEL,
                output_format="mp3_44100_128",
            )
            output_path.write_bytes(b"".join(audio))
        except ApiError as e:
            if _is_quota_exceeded(e):
                raise QuotaExceeded(str(e)) from e
            raise TTSFailed(str(e)) from e
        except (ConnectionError, TimeoutError) as e:
            raise TTSFailed(str(e)) from e

    retry_call(
        _guarded_call,
        (TTSFailed,),
        on_retry=lambda attempt, wait, exc: logger.warning(
            "TTS retrying in %ds (attempt %d): %s", wait, attempt, exc
        ),
    )
