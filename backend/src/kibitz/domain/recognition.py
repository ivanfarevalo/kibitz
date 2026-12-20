"""What recognizers produce: text read off a screen, and the titles recognised from it.

Every recognition strategy (OCR, vision LLM, poster-image search, voice) ends in a
`Recognition`, so one evaluation harness can score them all (ADR 0004).
"""

from dataclasses import dataclass

from kibitz.domain.models import TitleKind


@dataclass(frozen=True, slots=True)
class Box:
    """A region of the frame as fractions (0-1), origin top-left, so it fits any screen size."""

    x: float
    y: float
    w: float
    h: float

    def __post_init__(self) -> None:
        for name, value in (("x", self.x), ("y", self.y), ("w", self.w), ("h", self.h)):
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"Box.{name}={value} is outside 0-1")


@dataclass(frozen=True, slots=True)
class TextRegion:
    """One piece of text read off the frame (a line of OCR, a title a vision model saw)."""

    text: str
    confidence: float  # 0-1, the reader's own confidence
    box: Box | None = None
    # Hints for the lookup, when the reader has them: the year and whether it's a movie or a
    # series (printed on screen, or recognised by a vision model). None means unknown.
    year: int | None = None
    kind: TitleKind | None = None


@dataclass(frozen=True, slots=True)
class TextReading:
    """Everything a text reader found in one frame, and what reading it cost."""

    regions: tuple[TextRegion, ...]
    cost_usd: float = 0.0


@dataclass(frozen=True, slots=True)
class RecognizedTitle:
    imdb_id: str
    title: str
    confidence: float  # 0-1, combined: how sure we are this title is on screen
    box: Box | None = None
    source_text: str | None = None  # the text it was matched from, if any


@dataclass(frozen=True, slots=True)
class Recognition:
    """A recognizer's answer for one frame."""

    titles: tuple[RecognizedTitle, ...]
    cost_usd: float = 0.0
    unmatched_text: tuple[str, ...] = ()  # read but not confidently matched (for debugging)
