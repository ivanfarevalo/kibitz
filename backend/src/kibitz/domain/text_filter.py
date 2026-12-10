"""Drop text that can't be a title before it reaches the lookup (precision first).

A streaming screen is full of text that isn't a title: row headers, buttons, service names,
season and episode labels, durations, ratings, "98% Match". Most of it already fails the
lookup's similarity bar, but short words like "Play", "Home" or "Max" are real titles too and
would match confidently. Dropping them costs a little recall on those few titles and avoids
showing a rating for a button.

Number-only text is dropped too, so OCR won't recognise titles like "1917" or "300". That's
deliberate: years and durations next to every tile would otherwise become wrong matches.
"""

import re
from collections.abc import Iterable

from kibitz.domain.normalize import normalize
from kibitz.domain.recognition import TextRegion

MIN_LETTERS = 2

# Normalised (see normalize()): lowercase, no punctuation, "&" -> "and", "+" dropped.
UI_PHRASES: frozenset[str] = frozenset(
    {
        # services and their logos
        "netflix", "n", "prime video", "prime", "amazon", "disney", "hulu", "max", "hbo max",
        "hbo", "apple tv", "tv", "paramount", "peacock", "youtube", "crunchyroll",
        # navigation and buttons
        "home", "search", "play", "resume", "watch now", "watch", "more info", "info",
        "details", "episodes", "trailer", "trailers", "add to list", "my list", "my stuff",
        "browse", "categories", "kids", "profiles", "settings", "back", "menu", "live",
        "movies", "tv shows", "shows", "series", "sports", "news", "games",
        # row headers
        "continue watching", "trending now", "new and popular", "new popular",
        "popular on netflix", "because you watched", "watch again", "new releases",
        "recently added", "leaving soon", "coming soon", "only on netflix", "top picks for you",
        "we think youll love these", "included with prime", "free with ads", "new episodes",
        "new episode", "new season", "award winning", "critically acclaimed",
        # badges and ratings
        "new", "hd", "4k", "uhd", "hdr", "dolby vision", "dolby atmos", "cc", "ad",
        "audio description", "subtitles", "tv ma", "tv 14", "tv pg", "tv y7", "tv y", "tv g",
        "pg 13", "pg", "r", "g", "nc 17", "18", "16", "13", "7",
    }
)  # fmt: skip

UI_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^[\d ]+$"),  # numbers only: years, counts, ages
    re.compile(r"^\d+ match$"),  # "98% Match"
    re.compile(r"^top \d+"),  # "Top 10 in the U.S. Today"
    re.compile(r"^(season|series|part|episode|ep|chapter|volume|vol|s|e) ?\d+\b"),
    re.compile(r"^s ?\d+ ?e ?\d+\b"),  # "S2:E5"
    re.compile(r"^\d+ (seasons?|episodes?|parts?|chapters?)$"),
    re.compile(r"^(\d+ ?(h|hr|hrs|hour|hours))? ?(\d+ ?(m|min|mins|minutes))?$"),  # durations
)


def is_title_like(text: str) -> bool:
    norm = normalize(text)
    if sum(ch.isalpha() for ch in norm) < MIN_LETTERS:
        return False
    if norm in UI_PHRASES:
        return False
    return not any(pattern.match(norm) for pattern in UI_PATTERNS)


def keep_title_like(regions: Iterable[TextRegion]) -> tuple[TextRegion, ...]:
    """Regions whose text could plausibly be a title, in their original order."""
    return tuple(region for region in regions if is_title_like(region.text))
