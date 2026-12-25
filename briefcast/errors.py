_TRY_LATER = "Run the same command again later. Briefcast does not pay again for the saved steps."


class BriefcastError(Exception):
    """Base class for all Briefcast pipeline exceptions.

    `solution` tells the user what to do next. Each class has a default, and the code that raises the error can
    give a more exact one.
    """

    solution = "Run the same command again with --verbose to see the details."

    def __init__(self, message: str, *, solution: str | None = None) -> None:
        super().__init__(message)
        if solution is not None:
            self.solution = solution


class SourceNotFound(BriefcastError):
    """The audio file does not exist — non-retryable."""

    solution = "Correct the path. A YouTube address must start with https://."


class InvalidURL(BriefcastError, ValueError):
    """Malformed or non-YouTube URL — non-retryable."""

    solution = "Use a YouTube address or an audio file."


class DownloadFailed(BriefcastError):
    """yt-dlp download error — retryable."""

    solution = (
        "Check the address and your connection. If other videos also fail, "
        "update yt-dlp with: uv lock --upgrade-package yt-dlp"
    )


class TrimFailed(BriefcastError):
    """ffmpeg could not trim the audio — non-retryable."""

    solution = "Read the ffmpeg message, and make sure that the audio file plays."


class CompressFailed(BriefcastError):
    """ffmpeg could not compress the audio for transcription — non-retryable."""

    solution = "Read the ffmpeg message, and make sure that the audio file plays."


class TranscriptionFailed(BriefcastError):
    """Transcription API error — retryable."""

    solution = _TRY_LATER


class TranscriptionTimedOut(BriefcastError):
    """The podcast may be too long for one request — non-retryable, because each attempt might be billed."""

    solution = "The podcast may be too long. Use a shorter podcast, or --trim."


class UnsupportedLanguage(BriefcastError):
    """The podcast is not in a language that briefcast supports — non-retryable."""

    solution = "Use a podcast in English, Polish or German."


class LLMFailed(BriefcastError):
    """LLM API error, or an answer that fails the checks — retryable."""

    solution = _TRY_LATER


class RequestRejected(BriefcastError):
    """OpenRouter refused the request, for example a wrong key or no credits — non-retryable."""

    solution = "Check the settings in .env and your OpenRouter account."


class NoHighlightsFound(BriefcastError):
    """The transcript has no highlights — non-retryable."""

    solution = "Use another podcast."


class TTSFailed(BriefcastError):
    """Text-to-speech API error — retryable."""

    solution = _TRY_LATER


class AssembleFailed(BriefcastError):
    """ffmpeg encoding error — non-retryable."""

    solution = "Read the ffmpeg message, and update ffmpeg."
