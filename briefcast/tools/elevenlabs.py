import base64
import json
import time
from pathlib import Path

from elevenlabs import ElevenLabs
from elevenlabs.core import ApiError

from elevenlabs.types.export_options import ExportOptions_SegmentedJson, ExportOptions_Srt

from briefcast.errors import QuotaExceeded, TranscriptionFailed

_client: ElevenLabs | None = None

_RETRY_WAITS = [5, 15, 30]  # seconds between attempts; max 4 attempts, ~50s total


def _get_client() -> ElevenLabs:
    """Lazy init — ensures client is created after load_dotenv() has run."""
    global _client
    if _client is None:
        _client = ElevenLabs()
    return _client


def _is_quota_exceeded(error: ApiError) -> bool:
    """Distinguish quota exhaustion (non-retryable) from rate limiting (retryable).

    ElevenLabs returns quota errors as body: {"detail": {"status": "quota_exceeded", ...}}
    with status_code 401 (not 429).
    """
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

        if isinstance(content, dict) or isinstance(content, list):
            content = json.dumps(content, ensure_ascii=False, indent=2)

        (parent / f"{stem}{ext}").write_text(content)


def transcribe(audio_path: str) -> dict:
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
    last_error: Exception | None = None

    for _, wait in enumerate([0] + _RETRY_WAITS):
        if wait:
            time.sleep(wait)
        try:
            with open(audio_path, "rb") as f:
                result = client.speech_to_text.convert(
                    file=f,
                    model_id="scribe_v2",
                    timestamps_granularity="word",
                    diarize=True,
                    additional_formats=[ExportOptions_Srt(), ExportOptions_SegmentedJson()],
                )
            data = result.model_dump()
            cache_path.write_text(json.dumps(data))
            _extract_additional_formats(data, cache_path)
            return data

        except ApiError as e:
            if _is_quota_exceeded(e):
                raise QuotaExceeded(str(e)) from e
            last_error = TranscriptionFailed(str(e))

        except (ConnectionError, TimeoutError) as e:
            last_error = TranscriptionFailed(str(e))

    raise TranscriptionFailed("Transcription failed after 4 attempts") from last_error
