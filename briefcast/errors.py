class TranscriptionFailed(Exception):
    """ElevenLabs Scribe transient error — retryable."""


class QuotaExceeded(Exception):
    """ElevenLabs free tier quota exhausted — non-retryable."""


class LLMFailed(Exception):
    """LLM API error — retryable."""


class NoHighlightsFound(Exception):
    """Zero actionable insights found in transcript — non-retryable."""


class TTSFailed(Exception):
    """ElevenLabs TTS error — retryable for transient API failures."""


class AssembleFailed(Exception):
    """ffmpeg encoding error — non-retryable."""


class InvalidURL(ValueError):
    """Malformed or non-YouTube URL — non-retryable.

    Subclasses ValueError so callers can catch it as a validation error distinct from I/O failures.
    """


class DownloadFailed(Exception):
    """yt-dlp download error — retryable."""
