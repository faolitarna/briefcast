from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class LLMResult:
    """Content and cost from a single LLM call."""

    content: str
    cost: float


@dataclass
class TranscriptionResult:
    """Result of transcription: transcript data and the cost that OpenRouter reports.

    `saved` is true if the data comes from an earlier run, here and in the results of the other steps.
    """

    data: dict[str, Any]
    cost: float
    saved: bool = False


@dataclass
class DownloadResult:
    """The audio file of a video."""

    audio_path: Path
    saved: bool


@dataclass
class AudioSegment:
    """A text segment to be synthesised to speech."""

    text: str
    cache_name: str


@dataclass
class SpeechResult:
    """The audio files of a run, in order, and the estimated cost of those that this run made."""

    audio_paths: list[Path]
    cost: float
    saved: bool = False


@dataclass
class Chapter:
    """One highlight chapter, structured for TTS and audio assembly.

    `quotes` are source-transcript excerpts used to ground the highlight;
    they are never synthesised to audio.
    `reasoning` is the LLM's chain-of-thought; it is discarded after extraction.
    """

    title: str
    script: str
    quotes: list[str]
    reasoning: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Chapter:
        return cls(
            title=data["title"],
            script=data["script"],
            quotes=data["quotes"],
            reasoning=data["reasoning"],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "script": self.script,
            "quotes": self.quotes,
            "reasoning": self.reasoning,
        }


@dataclass
class ExtractionResult:
    """Full output of the highlight extractor: framing text plus chapters."""

    overview: str
    closing: str
    chapters: list[Chapter]
    llm_cost: float = field(default=0.0, repr=False)
    saved: bool = field(default=False, repr=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ExtractionResult:
        return cls(
            overview=data["overview"],
            closing=data["closing"],
            chapters=[Chapter.from_dict(c) for c in data["chapters"]],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "overview": self.overview,
            "closing": self.closing,
            "chapters": [c.to_dict() for c in self.chapters],
        }


def untested() -> int:
    return 1
