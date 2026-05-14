import base64
import json
import os
from pathlib import Path

from elevenlabs import ElevenLabs
from elevenlabs.core import ApiError
from elevenlabs.types.export_options import ExportOptions_SegmentedJson, ExportOptions_Srt

from briefcast.errors import QuotaExceeded, TranscriptionFailed, TTSFailed
from briefcast.models import Chapter
from briefcast.tools.retry import retry_call

_client: ElevenLabs | None = None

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

    def _on_retry(attempt: int, wait: int, error: Exception) -> None:
        print(f"[Transcribe] retrying in {wait}s (attempt {attempt})...")

    data = retry_call(_guarded_call, (TranscriptionFailed,), on_retry=_on_retry)
    cache_path.write_text(json.dumps(data, ensure_ascii=False))
    _extract_additional_formats(data, cache_path)
    return data


def synthesise_chapters(chapters: list[Chapter], work_dir: Path, lang: str = "EN") -> list[Path]:
    """Synthesise each chapter to one MP3. Title and script separated by SSML <break>.

    ElevenLabs charges by spoken characters — SSML tags don't count toward quota.
    """
    voice_id = _resolve_voice_id(lang)
    work_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    lang_lower = lang.lower()
    for i, chapter in enumerate(chapters):
        cache_path = work_dir / f"ch_{i}_{lang_lower}.mp3"
        if cache_path.exists():
            print(f"[TTS] {cache_path.name}: cache hit, skipping")
            paths.append(cache_path)
            continue

        # SSML tags don't count toward ElevenLabs' per-request char limit.
        spoken_chars = len(chapter.title) + len(chapter.script)
        if spoken_chars > _MAX_TTS_CHARS:
            raise TTSFailed(
                f"Chapter {i} is {spoken_chars} spoken chars, exceeds {_MAX_TTS_CHARS} limit"
            )

        text = f'<speak>{chapter.title}<break time="1.5s"/>{chapter.script}</speak>'
        print(f"[TTS] {cache_path.name}: synthesising {spoken_chars} chars — \"{chapter.title}\"")
        _call_tts(text, cache_path, voice_id)
        print(f"[TTS] {cache_path.name}: done")
        paths.append(cache_path)

    return paths


def check_quota(estimated_chars: int) -> None:
    """Raise QuotaExceeded if estimated_chars exceeds remaining ElevenLabs quota."""
    client = _get_client()
    sub = client.user.get_subscription()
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

    def _on_retry(attempt: int, wait: int, error: Exception) -> None:
        print(f"[TTS] retrying in {wait}s (attempt {attempt})...")

    retry_call(_guarded_call, (TTSFailed,), on_retry=_on_retry)
