import base64
import json
import os
import time
from pathlib import Path

from elevenlabs import ElevenLabs
from elevenlabs.core import ApiError

from elevenlabs.types.export_options import ExportOptions_SegmentedJson, ExportOptions_Srt

from briefcast.errors import QuotaExceeded, TranscriptionFailed, TTSFailed
from briefcast.models import Chapter

_client: ElevenLabs | None = None

_RETRY_WAITS = [5, 15, 30]  # seconds between attempts; max 4 attempts, ~50s total

_VOICE_IDS: dict[str, str] = {
    "EN": "Z3R5wn05IrDiVCyEkUrK",
    "PL": "",  # set ELEVENLABS_VOICE_PL env var
    "DE": "",  # set ELEVENLABS_VOICE_DE env var
}
_TTS_MODEL = "eleven_multilingual_v2"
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
    last_error: Exception | None = None
    attempts = 1 + len(_RETRY_WAITS)

    for attempt, wait in enumerate(([0] + _RETRY_WAITS), start=1):
        if wait:
            print(f"[Transcribe] retrying in {wait}s (attempt {attempt}/{attempts})...")
            time.sleep(wait)
        try:
            print(f"[Transcribe] attempt {attempt}/{attempts}: calling Scribe v2...")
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
            print(f"[Transcribe] attempt {attempt}/{attempts} failed: {e.status_code} {e.body}")
            last_error = TranscriptionFailed(str(e))

        except (ConnectionError, TimeoutError) as e:
            print(f"[Transcribe] attempt {attempt}/{attempts} failed: {e}")
            last_error = TranscriptionFailed(str(e))

    raise TranscriptionFailed(f"Transcription failed after {attempts} attempts: {last_error}") from last_error


def synthesise_chapters(chapters: list[Chapter], work_dir: Path, lang: str = "EN") -> list[Path]:
    """Synthesise each chapter as two MP3s (title then script) with a silence gap between.

    Returns a flat list [ch0_title, ch0_script, ch1_title, ch1_script, ...].
    concat_to_m4a inserts 1.5s silence between every item, so title→script and
    script→next-title both get the same gap — no changes needed in ffmpeg layer.
    """
    voice_id = _resolve_voice_id(lang)
    work_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    lang_lower = lang.lower()
    for i, chapter in enumerate(chapters):
        for part, text in (("t", chapter.title), ("s", chapter.script)):
            cache_path = work_dir / f"ch_{i}{part}_{lang_lower}.mp3"
            if cache_path.exists():
                print(f"[TTS] {cache_path.name}: cache hit, skipping")
                paths.append(cache_path)
                continue
            if len(text) > _MAX_TTS_CHARS:
                raise TTSFailed(
                    f"Chapter {i} {part} is {len(text)} chars, exceeds {_MAX_TTS_CHARS} limit"
                )
            print(f"[TTS] {cache_path.name}: synthesising {len(text)} chars")
            _call_tts(text, cache_path, voice_id)
            print(f"[TTS] {cache_path.name}: done")
            paths.append(cache_path)

    return paths


def _call_tts(text: str, output_path: Path, voice_id: str) -> None:
    client = _get_client()
    last_error: Exception | None = None
    attempts = 1 + len(_RETRY_WAITS)

    for attempt, wait in enumerate(([0] + _RETRY_WAITS), start=1):
        if wait:
            print(f"[TTS] retrying in {wait}s (attempt {attempt}/{attempts})...")
            time.sleep(wait)
        try:
            audio = client.text_to_speech.convert(
                voice_id=voice_id,
                text=text,
                model_id=_TTS_MODEL,
                output_format="mp3_44100_128",
            )
            output_path.write_bytes(b"".join(audio))
            return
        except ApiError as e:
            if _is_quota_exceeded(e):
                raise QuotaExceeded(str(e)) from e
            print(f"[TTS] attempt {attempt}/{attempts} failed: {e.status_code} {e.body}")
            last_error = TTSFailed(str(e))
        except (ConnectionError, TimeoutError) as e:
            print(f"[TTS] attempt {attempt}/{attempts} failed: {e}")
            last_error = TTSFailed(str(e))

    raise TTSFailed(f"TTS failed after {attempts} attempts: {last_error}") from last_error
