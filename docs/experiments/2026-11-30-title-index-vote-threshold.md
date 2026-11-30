# How many titles should the index hold, and how good is lookup?

- **Date:** 2026-11-30 · **Stage:** 1 · **Status:** done

## Hypothesis

The original spec guessed that filtering IMDb to movies and series with 500+ votes leaves "a few
hundred thousand" titles. A lower threshold should raise recall on obscure titles at some cost
to precision, size and speed.

## Setup

- IMDb datasets downloaded 2026-11-29 (`title.basics` 231 MB, `title.akas` 525 MB,
  `title.ratings` 9 MB, gzipped).
- `python -m kibitz.indexing` on a MacBook Air M2 (8 GB), Python 3.12, SQLite 3.43.
- Lookup eval: `tests/eval/test_lookup_real.py`, 34 titles with known IMDb IDs (exact, typo,
  dropped "The", 2-letter titles, remakes, aliases, latest-season years, roman numerals) plus 5
  streaming-UI strings that must not match. Service-level timing, warm OS cache.

## Results

Titles of the four kept types, by minimum votes:

| Min votes | Titles |
|---|---|
| 100 | 208,169 |
| 250 | 137,277 |
| 500 | 96,546 |
| 1,000 | 65,995 |
| 5,000 | 24,530 |

Head-to-head on the eval:

| Variant | Titles | Names | DB size | Recall | Wrong | p50 | p95 |
|---|---|---|---|---|---|---|---|
| **500 votes** | 96.5k | 192k | 42 MB | 33/34 (97%) | **0** | 52 ms | 167 ms |
| 100 votes | 208k | 369k | 83 MB | 33/34 (97%) | **1** | 71 ms | 254 ms |

Build time at 500 votes: ~64 s (akas 46 s, basics 14 s, ratings 1 s, write 2 s), peak memory
under 200 MB.

## What I learned

- The spec's estimate was off by ~3x: at 500 votes there are 96.5k titles, not hundreds of
  thousands. The build's own sanity check (minimum 100k titles) caught it on the first run.
- More titles hurt precision: at 100 votes "Godfather Part 2" matched an obscure title instead of
  failing safely. A bigger catalogue gives the fuzzy matcher more ways to be wrong.
- The eval found a real bug before any user did: "Fast & Furious" matched the 2001 film because
  that film has "Fast and Furious" as an alias. Fix: exact hits on a title's main name outrank
  hits on another title's alias.
- Trigram OR-queries are the latency hot spot: common trigrams ("the", "ing") match tens of
  thousands of names that bm25 then has to rank.

## Decision

Keep 500 votes ([ADR 0005](../decisions/0005-title-index-sqlite-trigram.md)). Follow-ups:
normalise roman numerals, prune common trigrams, try a lower threshold only for recent releases.

**Update:** the build's sanity floor was left at 100k, so the first nightly CI run failed loudly
(as designed). Lowered to `DEFAULT_MIN_TITLES = 80_000`, ~17% below today's count, with a test
that keeps the floor below the last measured build.

## Cost and teardown

Local only; no cloud resources.
