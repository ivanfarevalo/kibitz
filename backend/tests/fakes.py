"""Fakes that implement the real ports, so tests read like real usage (fakes over mocks)."""

from kibitz.domain.models import Candidate, IndexInfo, Title
from kibitz.domain.normalize import normalize
from kibitz.domain.recognition import TextReading, TextRegion


class FakeTitleIndex:
    """TitleIndex over a few titles: every title is a candidate for every query."""

    def __init__(self, titles: list[Title]) -> None:
        self._titles = {t.imdb_id: t for t in titles}

    def search(self, query: str, limit: int) -> list[Candidate]:
        return [Candidate(t, normalize(t.title), True) for t in self._titles.values()][:limit]

    def get(self, imdb_id: str) -> Title | None:
        return self._titles.get(imdb_id)

    def info(self) -> IndexInfo | None:
        return None


class FakeTextReader:
    """TextReader that returns fixed regions, or raises if given an exception."""

    def __init__(self, regions: list[TextRegion], cost_usd: float = 0.0) -> None:
        self._reading = TextReading(regions=tuple(regions), cost_usd=cost_usd)
        self.calls = 0

    def read(self, image: bytes) -> TextReading:
        self.calls += 1
        return self._reading
