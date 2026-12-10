"""Protocols the services depend on. Adapters implement them; only main.py picks which.

Keep each one small (one or two methods): interface segregation keeps fakes trivial.
"""

from collections.abc import Iterable
from typing import Protocol

from kibitz.domain.evaluation import LabeledSample
from kibitz.domain.models import Candidate, IndexInfo, Title
from kibitz.domain.recognition import Recognition, TextReading


class TitleIndex(Protocol):
    """Read-only search over known titles and their aliases."""

    def search(self, query: str, limit: int) -> list[Candidate]:
        """Candidates whose names resemble `query` (already normalised), best-first-ish.

        Raises IndexUnavailableError if the index can't be opened.
        """
        ...

    def get(self, imdb_id: str) -> Title | None: ...

    def info(self) -> IndexInfo | None:
        """Build metadata, or None if the index is unavailable."""
        ...


class TextReader(Protocol):
    """Reads text off a frame: OCR, or a vision model asked for the titles it can see."""

    def read(self, image: bytes) -> TextReading:
        """Text regions found in an encoded image (JPEG/PNG), with boxes as 0-1 fractions."""
        ...


class Recognizer(Protocol):
    """Frame in, titles out. Every recognition strategy is one of these (ADR 0004)."""

    @property
    def name(self) -> str:
        """Short identifier used in evaluation reports, e.g. "rapidocr+lookup"."""
        ...

    def recognize(self, image: bytes) -> Recognition: ...


class LabeledDataset(Protocol):
    """Frames with the titles a person can see on them, for evaluation."""

    def samples(self) -> Iterable[tuple[LabeledSample, bytes]]:
        """Each labelled frame with its encoded image bytes."""
        ...
