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


class UnsupportedLanguage(ValueError):
    """Input podcast language not in supported set (EN/PL/DE) — non-retryable."""


class InvalidURL(ValueError):
    """Malformed or non-YouTube URL — non-retryable."""


class DownloadFailed(Exception):
    """yt-dlp download error — retryable."""
