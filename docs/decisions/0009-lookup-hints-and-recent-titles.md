# 0009. Lookup takes year and kind hints; recent titles need fewer votes

- **Status:** accepted
- **Date:** 2026-12-20

## Context

On 75 labelled Netflix photos, Claude read 96% of the titles correctly, but the lookup turned
only about 90% into the right IMDb title
([experiment](../experiments/2026-12-20-recognition-on-netflix-photos.md)). The rest failed in
two ways:

- **Same name, wrong title.** *Love*, *Taxi*, *White Noise*, *The Gentlemen*: an exact name is
  accepted outright and the most-voted title of that name wins, which on a streaming home page
  is often the older film rather than the series or the new release on screen.
- **Not in the index.** Every labelled title missing from the index was a 2026 release, either
  under the 500-vote floor of ADR 0005 or newer than the last download.

## Decision

- **Hints.** `LookupService.lookup(text, year=None, kind=None)`: `kind` is `"movie"` or
  `"series"`, what a streaming UI can tell apart (`tvMovie` counts as a movie, `tvMiniSeries` as
  a series). A matching kind earns `kind_bonus` (5) rank points; a mismatch costs `kind_penalty`
  (25) similarity points, enough to reject, the same shape as the existing year rule. Both live
  in `MatchPolicy`.
- **Readers pass hints.** `TextRegion` carries optional `year` and `kind`, and
  `TextLookupRecognizer` hands them to the lookup. OCR leaves them empty for now.
- **Claude gives hints from two sources, kept apart:** `shown_year`/`shown_kind` (printed on
  screen: "Show", "3 Seasons", "2018") and `known_year`/`known_kind` (Claude recognises the
  title from its artwork, cast or context). The screen wins when both are given. They're
  separate so the two sources can be scored on their own.
- **Recent titles need fewer votes.** Titles that started this year or last need 100 votes
  instead of 500 (`--recent-min-votes`, recorded in the index metadata). The rule moves with the
  build date, so a title must still reach 500 votes once it's older.
- **The HTTP API is unchanged.** `/lookup` still takes `title` and `year`; adding `kind` there
  is an API change for later.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Refuse exact-name collisions without hints | Never shows a wrong same-name title | Loses *Dune*, *The Office* and every famous title with an obscure namesake |
| Prefer series, or recent titles, on ties | No reader change | A guess about one service's catalogue, wrong elsewhere |
| A streaming-availability catalogue (what Netflix carries) | The real prior for "which *Love*" | A new data source and dependency; later, if hints aren't enough |
| 100 votes for all titles | Simplest | One wrong match in the lookup eval and 2x size (ADR 0005) |
| **Hints + a recent-title floor** | Uses what the screen and reader already know; small index growth | Hints from Claude's knowledge can be wrong, and a wrong hint rejects the right title |

## Consequences

- The index grows from about 96.9k to 103k titles (44 MB); the lookup eval stays at 0 wrong.
- A wrong hint now costs recall rather than precision: it rejects a match, it can't create a
  wrong one by itself. The experiment write-up reports the screen-only and screen + known hints
  separately.
- The lookup eval gains same-name and 2026-release cases, so it needs an index built after
  2026-12-20 (`just build-index`).
- Follow-ups: pass `kind` through `/lookup`; read "Show"/"Movie" with OCR on a focused tile.
