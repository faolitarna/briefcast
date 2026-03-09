class TranscriptionFailed(Exception):
    """ElevenLabs Scribe transient error — retryable."""


class QuotaExceeded(Exception):
    """ElevenLabs free tier quota exhausted — non-retryable."""
