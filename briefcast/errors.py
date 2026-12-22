class BriefcastError(Exception):
    """Base class for all Briefcast pipeline exceptions."""


class InvalidURL(BriefcastError, ValueError):
    """Malformed or non-YouTube URL — non-retryable."""


class DownloadFailed(BriefcastError):
    """yt-dlp download error — retryable."""


class TrimFailed(BriefcastError):
    """ffmpeg could not trim the audio — non-retryable."""


class CompressFailed(BriefcastError):
    """ffmpeg could not compress the audio for transcription — non-retryable."""


class TranscriptionFailed(BriefcastError):
    """Transcription API error — retryable."""


class TranscriptionTimedOut(BriefcastError):
    """The podcast may be too long for one request — non-retryable, because each attempt might be billed."""


class LLMFailed(BriefcastError):
    """LLM API error, or an answer that fails the checks — retryable."""


class RequestRejected(BriefcastError):
    """OpenRouter refused the request, for example a wrong key or no credits — non-retryable."""


class NoHighlightsFound(BriefcastError):
    """Zero actionable insights found in transcript — non-retryable."""


class TTSFailed(BriefcastError):
    """Text-to-speech API error — retryable."""


class AssembleFailed(BriefcastError):
    """ffmpeg encoding error — non-retryable."""
