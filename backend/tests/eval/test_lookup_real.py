"""Lookup accuracy and latency against the REAL title index (skipped if it isn't built).

Run with `just eval-lookup` after `just build-index`. The index is the one the app uses
(`DATA_DIR`, so worktrees share the main checkout's); `KIBITZ_EVAL_DB` overrides it, to compare
candidate builds. Precision is a hard rule (no wrong
match, ever); recall has a floor. Hard cases are kept on purpose: they show what to improve.
"""

import os
import statistics
import time
from pathlib import Path

import pytest

from kibitz.adapters.sqlite_index import SqliteTitleIndex
from kibitz.config import Settings
from kibitz.domain.errors import NoConfidentMatchError
from kibitz.domain.models import TitleKind
from kibitz.services.lookup import LookupService

BACKEND = Path(__file__).parents[2]


def _index_path() -> Path:
    if override := os.environ.get("KIBITZ_EVAL_DB"):
        return Path(override)
    data_dir = Settings().data_dir.expanduser()
    return (data_dir if data_dir.is_absolute() else BACKEND / data_dir) / "imdb.db"


DB = _index_path()

pytestmark = [
    pytest.mark.real_index,
    pytest.mark.skipif(not DB.is_file(), reason=f"real title index not built at {DB}"),
]

# (query, year, kind, expected imdb_id or None for "must not match")
CASES: list[tuple[str, int | None, TitleKind | None, str | None]] = [
    ("Breaking Bad", None, None, "tt0903747"),
    ("STRANGER THINGS", None, None, "tt4574334"),
    ("stranger thngs", None, None, "tt4574334"),  # typo, as from OCR or a mis-heard word
    ("The Shawshank Redemption", None, None, "tt0111161"),
    ("Shawshank Redemption", None, None, "tt0111161"),  # dropped "The"
    ("Us", None, None, "tt6857112"),  # two characters: no trigrams
    ("Us", 2019, None, "tt6857112"),
    ("You", None, None, "tt7335184"),
    ("The Office", None, None, "tt0386676"),  # US remake beats the UK original on popularity
    ("The Office", 2001, None, "tt0290978"),
    ("Dune", None, None, "tt1160419"),
    ("Dune", 1984, None, "tt0087182"),
    ("Fast & Furious", None, None, "tt1013752"),
    ("Amelie", None, None, "tt0211915"),
    ("Money Heist", None, None, "tt6468322"),  # English alias of "La casa de papel"
    ("Squid Game", None, None, "tt10919420"),
    ("The Crown", 2023, None, "tt4786824"),  # latest-season year, not the start year
    ("Ozark", None, None, "tt5071412"),
    ("Wednesday", None, None, "tt13443470"),
    ("Inception", None, None, "tt1375666"),
    ("Lost", None, None, "tt0411008"),
    ("Spider-Man: Into the Spider-Verse", None, None, "tt4633694"),
    ("Oppenheimer", None, None, "tt15398776"),
    ("Bridgerton", None, None, "tt8740790"),
    ("The Witcher", None, None, "tt5180504"),
    ("Game of Thrones", None, None, "tt0944947"),
    ("Spirited Away", None, None, "tt0245429"),
    ("Grey's Anatomy", None, None, "tt0413573"),
    ("The Queen's Gambit", None, None, "tt10048342"),
    ("Arcane", None, None, "tt11126994"),
    ("Black Mirror", None, None, "tt2085059"),
    ("The Godfather Part II", None, None, "tt0071562"),
    ("Godfather Part 2", None, None, "tt0071562"),  # hard: roman numerals
    ("Mission Impossible Dead Reckoning", None, None, "tt9603212"),  # hard: "Part One" missing
    # Streaming UI text that must never become a rating:
    ("Continue Watching", None, None, None),
    ("Top 10 in the US Today", None, None, None),
    ("Because you watched", None, None, None),
    ("My List", None, None, None),
    ("xqzv blorp", None, None, None),
    # Same name, told apart by a year or a kind (movie or series) from the screen or the reader:
    ("Love", None, "series", "tt4061080"),  # the 2016 series, not the more-voted 2015 film
    ("Love", 2015, None, "tt3774694"),
    ("The Gentlemen", None, "series", "tt13210838"),
    ("Taxi", 2004, None, "tt0316732"),
    ("White Noise", 2022, None, "tt6160448"),
    ("#Alive", 2020, None, "tt10620868"),  # "#" is dropped: the year decides
    ("Moonrise", None, "series", "tt20672482"),  # 2025 anime, kept by the recent-title floor
    ("Pride and Prejudice", 2026, "series", "tt36475261"),  # a 2026 release
    ("Trinity", None, None, "tt37433759"),  # 2026; an old film has it as an alias
    ("Inception", None, "series", None),  # the only Inception is a film
]

MIN_RECALL = 0.85


def test_lookup_accuracy_and_latency() -> None:
    service = LookupService(SqliteTitleIndex(DB))
    wrong: list[str] = []
    missed: list[str] = []
    latencies_ms: list[float] = []
    print(f"\n{'query':<36} {'hints':<12} {'expected':<11} {'got':<11} {'conf':>5} {'ms':>6}")
    for query, year, kind, expected in CASES:
        started = time.perf_counter()
        try:
            match = service.lookup(query, year, kind)
            got, conf = match.title.imdb_id, f"{match.confidence:.2f}"
        except NoConfidentMatchError:
            got, conf = None, "-"
        elapsed = (time.perf_counter() - started) * 1000
        latencies_ms.append(elapsed)
        verdict = "ok" if got == expected else ("MISS" if got is None else "WRONG")
        if verdict == "WRONG":
            wrong.append(f"{query!r} -> {got} (expected {expected})")
        elif verdict == "MISS":
            missed.append(query)
        hints = " ".join(str(h) for h in (year, kind) if h)
        print(
            f"{query:<36} {hints:<12} {expected or '-':<11} {got or '-':<11} {conf:>5} "
            f"{elapsed:6.1f} {verdict if verdict != 'ok' else ''}"
        )

    positives = [c for c in CASES if c[3] is not None]
    # Recall counts only correct answers: a wrong match is not a found title.
    wrong_positives = sum(1 for w in wrong if "expected None" not in w)
    found = len(positives) - len(missed) - wrong_positives
    recall = found / len(positives)
    p50 = statistics.median(latencies_ms)
    p95 = statistics.quantiles(latencies_ms, n=20)[-1]
    print(
        f"\nrecall {recall:.0%} ({found}/{len(positives)}), "
        f"wrong {len(wrong)}, latency p50 {p50:.1f} ms, p95 {p95:.1f} ms"
    )
    assert not wrong, f"precision violations: {wrong}"
    assert recall >= MIN_RECALL, f"recall {recall:.0%} below {MIN_RECALL:.0%}; missed {missed}"
