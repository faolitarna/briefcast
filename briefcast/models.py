from dataclasses import dataclass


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
    def from_dict(cls, d: dict) -> "Chapter":
        return cls(
            title=d["title"],
            script=d["script"],
            quotes=d["quotes"],
            reasoning=d["reasoning"],
        )


@dataclass
class ExtractionResult:
    """Full output of the highlight extractor: framing text plus chapters."""

    overview: str
    closing: str
    chapters: list[Chapter]
