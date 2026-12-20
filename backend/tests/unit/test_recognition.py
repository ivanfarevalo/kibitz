from collections.abc import Iterable

import pytest
from factories import make_title
from fakes import FakeTextReader, FakeTitleIndex

from kibitz.domain.recognition import Box, TextRegion
from kibitz.services.lookup import LookupService
from kibitz.services.recognition import TextLookupRecognizer

STRANGER = make_title("tt4574334", "Stranger Things", votes=1_400_000, type_="tvSeries")
OZARK = make_title("tt5071412", "Ozark", votes=400_000, type_="tvSeries")
BOX = Box(0.1, 0.2, 0.3, 0.05)


def recognizer(regions: list[TextRegion], cost: float = 0.0) -> TextLookupRecognizer:
    lookup = LookupService(FakeTitleIndex([STRANGER, OZARK]))
    return TextLookupRecognizer("fake+lookup", FakeTextReader(regions, cost), lookup)


def test_box_must_be_fractions() -> None:
    with pytest.raises(ValueError, match=r"Box\.w"):
        Box(0.1, 0.1, 1.5, 0.1)


def test_reads_then_matches_each_region() -> None:
    result = recognizer(
        [TextRegion("STRANGER THINGS", 0.9, BOX), TextRegion("Ozark", 1.0)]
    ).recognize(b"img")
    assert [t.imdb_id for t in result.titles] == ["tt5071412", "tt4574334"]  # by confidence
    stranger = result.titles[1]
    assert stranger.confidence == 0.9  # reader 0.9 x match 1.0
    assert stranger.box == BOX
    assert stranger.source_text == "STRANGER THINGS"


def test_unmatched_text_is_kept_for_debugging() -> None:
    result = recognizer([TextRegion("Continue Watching", 0.99)]).recognize(b"img")
    assert result.titles == ()
    assert result.unmatched_text == ("Continue Watching",)


def test_same_title_read_twice_keeps_the_most_confident() -> None:
    result = recognizer([TextRegion("Ozark", 0.6), TextRegion("OZARK", 0.95, BOX)]).recognize(
        b"img"
    )
    assert len(result.titles) == 1
    assert result.titles[0].confidence == 0.95
    assert result.titles[0].box == BOX


def test_reading_cost_is_passed_through() -> None:
    assert recognizer([], cost=0.0042).recognize(b"img").cost_usd == 0.0042


def test_name() -> None:
    assert recognizer([]).name == "fake+lookup"


def test_region_filter_runs_before_lookup() -> None:
    lookup = LookupService(FakeTitleIndex([STRANGER, OZARK]))
    reader = FakeTextReader([TextRegion("Play", 0.99), TextRegion("Ozark", 0.9)])
    seen: list[str] = []

    def only_ozark(regions: Iterable[TextRegion]) -> list[TextRegion]:
        regions = list(regions)
        seen.extend(r.text for r in regions)
        return [r for r in regions if r.text == "Ozark"]

    result = TextLookupRecognizer("f", reader, lookup, region_filter=only_ozark).recognize(b"i")
    assert seen == ["Play", "Ozark"]
    assert [t.imdb_id for t in result.titles] == ["tt5071412"]
    assert result.unmatched_text == ()  # filtered text isn't "unmatched"


def test_region_hints_reach_the_lookup() -> None:
    film = make_title("tt3774694", "Love", year=2015, votes=60_000, type_="movie")
    series = make_title("tt4061080", "Love", year=2016, votes=40_000, type_="tvSeries")
    lookup = LookupService(FakeTitleIndex([film, series]))
    regions = [TextRegion("LOVE", 0.9, kind="series")]
    result = TextLookupRecognizer("fake", FakeTextReader(regions), lookup).recognize(b"img")
    assert [t.imdb_id for t in result.titles] == ["tt4061080"]
