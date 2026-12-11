import pytest

from kibitz.domain.recognition import TextRegion
from kibitz.domain.text_filter import is_title_like, keep_title_like


@pytest.mark.parametrize(
    "text",
    [
        "Continue Watching",
        "Top 10 in the U.S. Today",
        "TOP 10",
        "Trending Now",
        "New & Popular",
        "Because You Watched",
        "My List",
        "Play",
        "Resume",
        "More Info",
        "NETFLIX",
        "prime video",
        "Disney+",
        "Max",
        "HD",
        "4K",
        "TV-MA",
        "PG-13",
        "98% Match",
        "Season 2",
        "S2:E5",
        "Episode 4",
        "3 Seasons",
        "10 Episodes",
        "1h 52m",
        "45m",
        "2 hr 10 min",
        "2023",
        "1917",  # deliberately dropped: number-only text is usually a year (see module docstring)
        "N",
        "!",
        "",
    ],
)
def test_drops_text_that_is_not_a_title(text: str) -> None:
    assert not is_title_like(text)


@pytest.mark.parametrize(
    "text",
    [
        "Stranger Things",
        "Us",  # two letters is enough
        "You",
        "Lost",
        "Se7en",
        "The Office",
        "Fast & Furious",
        "Money Heist",
        "Wednesday",
        "Squid Game",
        "Mission: Impossible - Dead Reckoning Part One",
        "Black Mirror",
        "The Crown",
    ],
)
def test_keeps_titles(text: str) -> None:
    assert is_title_like(text)


def test_keep_title_like_preserves_order() -> None:
    regions = [
        TextRegion("Continue Watching", 0.99),
        TextRegion("Ozark", 0.9),
        TextRegion("98% Match", 0.95),
        TextRegion("Dark", 0.8),
    ]
    assert [r.text for r in keep_title_like(regions)] == ["Ozark", "Dark"]
