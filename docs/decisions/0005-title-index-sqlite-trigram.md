# 0005. Title index: SQLite with FTS5 trigram search, titles with 500+ votes

- **Status:** accepted; amended by [0009](0009-lookup-hints-and-recent-titles.md) (kind hints, lower floor for recent titles)
- **Date:** 2026-11-30

## Context

Every recognition strategy (OCR, vision LLM, voice) ends with free text that must become one
IMDb title, and precision matters more than recall. We need fuzzy search over English titles
and aliases that is fast, tolerant of typos and OCR or speech errors, rebuilt daily from IMDb's
datasets, and cheap to host. The original spec assumed "a few hundred thousand" titles at 500
votes; measurement showed 96.5k ([experiment](../experiments/2026-11-30-title-index-vote-threshold.md)).

## Decision

- **Storage:** one read-only SQLite file (`imdb.db`) built by `python -m kibitz.indexing`,
  swapped in atomically. Searchable names = primary title, original title and English-region
  aliases (US, GB, CA, AU, IE, NZ, worldwide, or language "en"), normalised by the same
  `normalize()` used at query time.
- **Candidate search:** exact-name lookup (B-tree index; catches 1–2 character titles like "Us")
  plus an FTS5 `trigram` OR-query ranked by bm25, top 50.
- **Scoring:** `rapidfuzz` token-sort similarity decides acceptance (≥88, or ≥80 with an 8-point
  lead); popularity (log votes), a matching year and a primary-name hit only re-rank. A year
  outside a title's run costs 25 points (series match any year they were running).
- **Coverage:** movies, series, miniseries and TV movies with **at least 500 votes**.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Word-token FTS (`unicode61`) | Smaller, faster | Misses typos and split/merged words from OCR |
| Brute-force rapidfuzz over all names | Simplest | ~100 ms+ per query over 190k names; too slow for multi-title scans |
| Postgres `pg_trgm` / OpenSearch | Production-grade fuzzy search | A server to run and pay for; deferred to Stage 3 experiments |
| 100-vote threshold (208k titles) | Catches obscure and brand-new titles | One wrong match in the eval, 2x size, ~40% slower |

## Consequences

- The index is a single 42 MB file: ships in a volume, an S3 object or (later) to the phone.
- Lookup latency is p50 ~50 ms, p95 ~170 ms: fine for `/lookup`, too slow for a scan with ten
  OCR lines. Follow-ups: drop the most common trigrams via `fts5vocab`, and a match cache.
- Brand-new releases below 500 votes are missing. Follow-up: a lower threshold for titles from
  the last year or two, measured with the same eval. **Done in ADR 0009:** 100 votes for titles
  that started this year or last.
- Roman numerals vs digits ("Part 2" vs "Part II") are not normalised yet: the one known miss.
