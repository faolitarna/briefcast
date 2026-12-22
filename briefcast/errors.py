class BriefcastError(Exception):
    """Base class for all Briefcast pipeline exceptions."""


class InvalidURL(BriefcastError, ValueError):
    """Malformed or non-YouTube URL — non-retryable."""


class DownloadFailed(BriefcastError):
    """yt-dlp download error — retryable."""


class TranscriptionFailed(BriefcastError):
    """ElevenLabs Scribe transient error — retryable."""


class QuotaExceeded(BriefcastError):
    """ElevenLabs quota exhausted — non-retryable."""


class LLMFailed(BriefcastError):
    """LLM API error, or an answer that fails the checks — retryable."""


class RequestRejected(BriefcastError):
    """OpenRouter refused the request, for example a wrong key or no credits — non-retryable."""


class NoHighlightsFound(BriefcastError):
    """Zero actionable insights found in transcript — non-retryable."""


class TTSFailed(BriefcastError):
    """ElevenLabs TTS error — retryable."""


class AssembleFailed(BriefcastError):
    """ffmpeg encoding error — non-retryable."""
