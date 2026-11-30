"""Lookup accuracy and latency against the REAL title index (skipped if it isn't built).

Run with `just eval-lookup` after `just build-index`. Precision is a hard rule (no wrong
match, ever); recall has a floor. Hard cases are kept on purpose: they show what to improve.
"""

import os
import statistics
import time
from pathlib import Path

import pytest

from kibitz.adapters.sqlite_index import SqliteTitleIndex
from kibitz.domain.errors import NoConfidentMatchError
from kibitz.services.lookup import LookupService

DB = Path(os.environ.get("KIBITZ_EVAL_DB", Path(__file__).parents[2] / "data" / "imdb.db"))

pytestmark = [
    pytest.mark.real_index,
    pytest.mark.skipif(not DB.is_file(), reason=f"real title index not built at {DB}"),
]

# (query, year, expected imdb_id or None for "must not match")
CASES: list[tuple[str, int | None, str | None]] = [
    ("Breaking Bad", None, "tt0903747"),
    ("STRANGER THINGS", None, "tt4574334"),
    ("stranger thngs", None, "tt4574334"),  # typo, as from OCR or a mis-heard word
    ("The Shawshank Redemption", None, "tt0111161"),
    ("Shawshank Redemption", None, "tt0111161"),  # dropped "The"
    ("Us", None, "tt6857112"),  # two characters: no trigrams
    ("Us", 2019, "tt6857112"),
    ("You", None, "tt7335184"),
    ("The Office", None, "tt0386676"),  # US remake beats the UK original on popularity
    ("The Office", 2001, "tt0290978"),
    ("Dune", None, "tt1160419"),
    ("Dune", 1984, "tt0087182"),
    ("Fast & Furious", None, "tt1013752"),
    ("Amelie", None, "tt0211915"),
    ("Money Heist", None, "tt6468322"),  # English alias of "La casa de papel"
    ("Squid Game", None, "tt10919420"),
    ("The Crown", 2023, "tt4786824"),  # latest-season year, not the start year
    ("Ozark", None, "tt5071412"),
    ("Wednesday", None, "tt13443470"),
    ("Inception", None, "tt1375666"),
    ("Lost", None, "tt0411008"),
    ("Spider-Man: Into the Spider-Verse", None, "tt4633694"),
    ("Oppenheimer", None, "tt15398776"),
    ("Bridgerton", None, "tt8740790"),
    ("The Witcher", None, "tt5180504"),
    ("Game of Thrones", None, "tt0944947"),
    ("Spirited Away", None, "tt0245429"),
    ("Grey's Anatomy", None, "tt0413573"),
    ("The Queen's Gambit", None, "tt10048342"),
    ("Arcane", None, "tt11126994"),
    ("Black Mirror", None, "tt2085059"),
    ("The Godfather Part II", None, "tt0071562"),
    ("Godfather Part 2", None, "tt0071562"),  # hard: roman numerals
    ("Mission Impossible Dead Reckoning", None, "tt9603212"),  # hard: "Part One" missing
    # Streaming UI text that must never become a rating:
    ("Continue Watching", None, None),
    ("Top 10 in the US Today", None, None),
    ("Because you watched", None, None),
    ("My List", None, None),
    ("xqzv blorp", None, None),
]

MIN_RECALL = 0.85


def test_lookup_accuracy_and_latency() -> None:
    service = LookupService(SqliteTitleIndex(DB))
    wrong: list[str] = []
    missed: list[str] = []
    latencies_ms: list[float] = []
    print(f"\n{'query':<36} {'year':<5} {'expected':<11} {'got':<11} {'conf':>5} {'ms':>6}")
    for query, year, expected in CASES:
        started = time.perf_counter()
        try:
            match = service.lookup(query, year)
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
        print(
            f"{query:<36} {year or '':<5} {expected or '-':<11} {got or '-':<11} {conf:>5} "
            f"{elapsed:6.1f} {verdict if verdict != 'ok' else ''}"
        )

    positives = [c for c in CASES if c[2] is not None]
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
