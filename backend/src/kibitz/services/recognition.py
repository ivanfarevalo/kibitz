"""Compose a text reader (OCR, vision model) with title lookup into a full recognizer."""

from collections.abc import Callable, Iterable

from kibitz.domain.errors import NoConfidentMatchError
from kibitz.domain.recognition import Recognition, RecognizedTitle, TextRegion
from kibitz.ports import TextReader
from kibitz.services.lookup import LookupService


class TextLookupRecognizer:
    """Reads text off the frame, then matches each piece against the title index.

    A title's confidence is the reader's confidence times the match confidence, so a shaky
    read of a perfect match and a clean read of a shaky match both come out lower. Text that
    matches nothing confidently is kept in `unmatched_text` for debugging. An optional
    `region_filter` drops text that can't be a title (UI labels, durations) before lookup.
    """

    def __init__(
        self,
        name: str,
        reader: TextReader,
        lookup: LookupService,
        region_filter: Callable[[Iterable[TextRegion]], Iterable[TextRegion]] | None = None,
    ) -> None:
        self._name = name
        self._reader = reader
        self._lookup = lookup
        self._region_filter = region_filter

    @property
    def name(self) -> str:
        return self._name

    def recognize(self, image: bytes) -> Recognition:
        reading = self._reader.read(image)
        best: dict[str, RecognizedTitle] = {}
        unmatched: list[str] = []
        regions = reading.regions
        if self._region_filter is not None:
            regions = tuple(self._region_filter(regions))
        for region in regions:
            try:
                match = self._lookup.lookup(region.text, region.year, region.kind)
            except NoConfidentMatchError:
                unmatched.append(region.text)
                continue
            title = RecognizedTitle(
                imdb_id=match.title.imdb_id,
                title=match.title.title,
                confidence=round(region.confidence * match.confidence, 3),
                box=region.box,
                source_text=region.text,
            )
            current = best.get(title.imdb_id)
            if current is None or title.confidence > current.confidence:
                best[title.imdb_id] = title
        return Recognition(
            titles=tuple(sorted(best.values(), key=lambda t: t.confidence, reverse=True)),
            cost_usd=reading.cost_usd,
            unmatched_text=tuple(unmatched),
        )
