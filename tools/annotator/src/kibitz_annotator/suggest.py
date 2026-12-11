"""Title suggestions for the annotator, using Kibitz's own index, matching and OCR."""

from dataclasses import dataclass

from kibitz.adapters.rapidocr_reader import RapidOcrReader
from kibitz.adapters.sqlite_index import SqliteTitleIndex
from kibitz.domain.matching import choose, rank
from kibitz.domain.models import Title
from kibitz.domain.normalize import normalize
from kibitz.domain.recognition import Box
from kibitz.domain.text_filter import keep_title_like
from kibitz.services.lookup import LookupService
from kibitz.services.recognition import TextLookupRecognizer

from kibitz_annotator.images import crop

IMDB_URL = "https://www.imdb.com/title/{}/"


@dataclass(frozen=True, slots=True)
class Suggestion:
    imdb_id: str
    title: str
    year: int | None
    type: str
    rating: float
    votes: int
    similarity: float  # 0-100 text similarity to what was read or typed
    confident: bool  # the product's own lookup would accept this match
    source_text: str
    imdb_url: str
    matched_name: str = ""  # the normalised name that matched: an alias when it differs
    box: Box | None = None


def describe(title: Title) -> dict[str, object]:
    return {
        "imdb_id": title.imdb_id,
        "title": title.title,
        "year": title.year,
        "end_year": title.end_year,
        "type": title.type,
        "runtime": title.runtime,
        "genres": list(title.genres),
        "rating": title.rating,
        "votes": title.votes,
        "imdb_url": IMDB_URL.format(title.imdb_id),
    }


class Suggester:
    def __init__(self, index: SqliteTitleIndex) -> None:
        self.index = index
        self._ocr: RapidOcrReader | None = None  # loaded on first use (~1 s)

    @property
    def ocr(self) -> RapidOcrReader:
        if self._ocr is None:
            self._ocr = RapidOcrReader(min_confidence=0.3)
        return self._ocr

    def search(self, text: str, limit: int = 8) -> list[Suggestion]:
        """Ranked titles for free text (typed or read), best first, confident ones marked."""
        query = normalize(text)
        if not query:
            return []
        candidates = self.index.search(query, limit=50)
        best = choose(query, candidates)
        return [
            Suggestion(
                imdb_id=m.title.imdb_id,
                title=m.title.title,
                year=m.title.year,
                type=m.title.type,
                rating=m.title.rating,
                votes=m.title.votes,
                similarity=round(m.similarity, 1),
                confident=best is not None and best.title.imdb_id == m.title.imdb_id,
                source_text=text,
                imdb_url=IMDB_URL.format(m.title.imdb_id),
                matched_name=m.matched_text,
            )
            for m in rank(query, candidates)[:limit]
        ]

    def ocr_box(self, image: bytes, box: Box, limit: int = 6) -> tuple[list[str], list[Suggestion]]:
        """Read the text inside one tile, then search for it.

        Titles often wrap onto two lines, so the joined text is searched as well as each line.
        """
        reading = self.ocr.read(crop(image, box))
        lines = [r.text for r in keep_title_like(reading.regions)]
        queries = [" ".join(lines), *lines] if len(lines) > 1 else lines
        merged: dict[str, Suggestion] = {}
        for query in queries:
            for s in self.search(query, limit=limit):
                current = merged.get(s.imdb_id)
                if current is None or (s.confident, s.similarity) > (
                    current.confident,
                    current.similarity,
                ):
                    merged[s.imdb_id] = s
        ordered = sorted(merged.values(), key=lambda s: (s.confident, s.similarity), reverse=True)
        return [r.text for r in reading.regions], ordered[:limit]

    def ocr_photo(self, image: bytes) -> list[Suggestion]:
        """Confident titles found anywhere in the photo, with the box of the text they came from."""
        recognizer = TextLookupRecognizer(
            "rapidocr+lookup", self.ocr, LookupService(self.index), region_filter=keep_title_like
        )
        result = recognizer.recognize(image)
        out: list[Suggestion] = []
        for t in result.titles:
            title = self.index.get(t.imdb_id)
            if title is None:
                continue
            out.append(
                Suggestion(
                    imdb_id=title.imdb_id,
                    title=title.title,
                    year=title.year,
                    type=title.type,
                    rating=title.rating,
                    votes=title.votes,
                    similarity=round(t.confidence * 100, 1),
                    confident=True,
                    source_text=t.source_text or "",
                    imdb_url=IMDB_URL.format(title.imdb_id),
                    box=t.box,
                )
            )
        return out
