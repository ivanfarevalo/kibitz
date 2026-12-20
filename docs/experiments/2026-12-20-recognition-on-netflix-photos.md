# OCR or Claude vision for reading titles off TV photos, and what limits the lookup

- **Date:** 2026-12-20 · **Stage:** 1 · **Status:** done

## Hypothesis

1. Whole-photo OCR (the RapidOCR baseline) will struggle on real TV photos: perspective, glare,
   stylised title art, and unrelated text everywhere.
2. Cropping to the TV, flattening it, and reading **one tile at a time** will help a lot, because
   each tile then yields its own title and unrelated text is dropped.
3. A vision LLM (Claude) will read stylised titles that OCR can't, at a cost per scan.
4. Once reading is good, the title lookup becomes the limit: same-name titles and new releases.

## Setup

- **Dataset:** 75 photos of one Netflix TV (one room), labelled with the annotator (ADR 0007):
  291 title labels, 217 distinct titles. Photos 001–032 are one scrolling session through
  similar rows; 033+ were chosen for variety (dramas, films, anime, horror, banners, mid-scroll
  blur). Tiles that can't be identified are labelled `unidentified`, so reading them counts as
  a wrong match: precision is a lower bound. Before scoring, 8 wrong titles were fixed and 4
  unidentified tiles identified; 078 *King Arthur* is scored as *Legend of the Sword* (its tile
  shows the subtitle; the label still says the 2004 film).
- **Metrics:** per photo, distinct IMDb IDs. Recall = labelled titles found / labelled titles.
  Precision = right matches / all matches.
- **OCR:** RapidOCR (default `max_side_len` 2000) → UI-text filter → lookup. Per-tile: crop each
  tile from the flattened screen, OCR it, keep the best title-like line.
- **Claude:** `claude -p` on the developer's subscription (ADR 0008), Haiku 5.5 and Opus 5.5.
  *Whole*: the photo, the production prompt. *Tiles*: the labelled tiles cropped from the
  flattened screen, enlarged 1.9x, numbered on one sheet, one call per photo.
- **Index:** 2026-11-30 build (96.5k titles, ≥500 votes) unless stated; then a 2026-12-20
  refresh, with and without a lower floor for recent titles (ADR 0009).
- MacBook Air M2 (8 GB). Claude timings are per call, including Claude Code start-up, measured
  on about 10 photos run one at a time; the rest ran three at a time.

## Results

### OCR (2026-12-19, 2026-11-30 index)

| Variant | Recall | Precision | p50 per photo |
|---|---|---|---|
| Whole photo | 25% | 21% | 2.1 s |
| Per tile, labelled tiles | 48% | 66% | 4.1 s |
| Per tile, tiles found automatically (labelled TV outline) | 44% | 66% | 4.2 s |
| Per tile, labelled tiles, strict (match covers ≥60% of the letters) | 37% | 75% | 4.1 s |

- The first 32 (scrolling) photos flattered OCR: per tile 59% / 75% there, 40% / 57% on the
  variety photos.
- On those 32 photos, image preparation alone barely helped whole-photo OCR: full resolution
  36% / 17% at 5.2 s; cropping to the TV 38% / 26% at 1.6 s; crop + flatten 36% / 24%.
- The tile finder located 236 of 291 labelled title tiles. The TV-outline finder got 54 of 75
  outlines roughly right (IoU ≥ 0.7) and none precisely (IoU ≥ 0.9).

### Claude vision (2026-12-19, 2026-11-30 index, no hints)

| Reader | Recall | Precision | p50 per call | API-equivalent cost per photo |
|---|---|---|---|---|
| Haiku 5.5, whole photo | 77.0% | 88.5% | 6.1 s | $0.0016 |
| Haiku 5.5, tiles | 85.9% | 90.9% | 4.6 s | $0.0011 |
| Opus 5.5, whole photo | 89.0% | 92.5% | 5.3 s | $0.055 |
| Opus 5.5, tiles | 89.7% | 92.6% | 5.0 s | $0.040 |

Opus on tiles read 271 of the 283 named titles correctly (96%): most remaining errors were the
lookup, not the reading.

### Index refresh and recent titles (same Claude answers, rescored)

| Index | Titles | Haiku tiles | Opus tiles | Opus whole |
|---|---|---|---|---|
| 2026-11-30, ≥500 votes | 96.5k | 85.9% / 90.9% | 89.7% / 92.6% | 89.0% / 92.5% |
| 2026-12-20, ≥500 votes | 96.9k | 88.0% / 91.4% | 91.8% / 93.0% | 90.7% / 93.0% |
| + ≥100 votes if started 2025–2026 | 103.1k | 88.3% / 91.5% | 92.1% / 93.1% | 91.1% / 92.7% |
| + ≥50 votes if started 2025–2026 | 107.5k | 88.3% / 91.5% | 92.1% / 93.1% | 91.1% / 92.7% |

(recall / precision). Every labelled title missing from the old index was a 2026 release; five
of eight had passed 500 votes within three weeks. The lookup eval stayed at 0 wrong for all
three new indexes.

### Year and kind hints (2026-12-20, new answers, 103.1k index)

Claude was also asked for the year and kind (movie or series), separately as *shown* on screen
and as *known* (it recognises the title).

| Reader | No hints | Screen hints | Screen + known (year and kind) | **Screen year + known kind** | p50 | Cost per photo |
|---|---|---|---|---|---|---|
| Haiku 5.5, tiles | 89.7% / 91.6% | 89.7% / 91.6% | 88.0% / 94.5% | **91.8% / 94.3%** | 8.6 s | $0.0013 |
| Haiku 5.5, whole | 81.4% / 90.1% | 82.5% / 91.6% | 82.5% / 94.5% | **83.2% / 93.4%** | 9.7 s | $0.0018 |
| Opus 5.5, tiles | 91.8% / 92.7% | 92.4% / 93.4% | 94.8% / 96.2% | **94.5% / 95.8%** | 11.7 s | $0.045 |

- Wrong matches for Opus on tiles fell from 21 to 12; for Haiku on tiles from 24 to 16.
- Claude's remembered years hurt Haiku: it dated 2025–2026 shows (*Wayward*, *Apple Cider
  Vinegar*) wrongly and the year penalty rejected the right title. Its movie-or-series call was
  reliable. Using the screen's year and Claude's kind lost nothing for either model.
- Latency roughly doubled against the day before. The hint fields lengthen the answer, but the
  runs were on different days, so service load can't be ruled out.
- About half of Opus's remaining "wrong" matches look like label gaps: *Godless* (082) and
  *Trinity* (008) on partly visible tiles, *The Ring* (168), "Grifters" (047, the English name of
  the 2026 series *Rauls*), *Rurouni Kenshin* 2023 (100), and *The Staircase* (013: the 2004
  documentary series is on Netflix; the label says the 2022 drama). The real errors are new
  releases Claude doesn't know (*The Witness* 2026, *Secrets* 2026, *Pride and Prejudice* 2026)
  and *Taxi*.

## What I learned

- **Reading is nearly solved by a vision LLM; OCR isn't close.** Opus reads 96% of titles;
  per-tile OCR finds under half. Stylised logos (anime especially) are where OCR fails.
- **Splitting the screen into tiles is the biggest lever for OCR and for the cheap model.**
  OCR doubles its recall; Haiku gains 9 points. Opus doesn't need it: it already separates
  tiles in the whole photo. Tiles buy cost, not accuracy, at the top end.
- **Haiku on tiles is the price/accuracy sweet spot:** 92% / 94% for about $0.0013 a photo,
  about 1/35 of Opus on tiles. $20 covers about 15,000 such scans.
- **The bottleneck moved to the lookup.** Same-name titles (*Love*, *The Gentlemen*, *White
  Noise*) and brand-new releases caused most errors once reading was good. Fixes that cost
  nothing per scan (a fresher index, hints the reader already has) beat a bigger model.
- **A model's knowledge has a date.** Trust its "movie or series" call; take years only from
  the screen. A wrong hint costs recall, not precision, because a mismatch rejects.
- **A dataset of one scrolling session misleads.** 32 photos of the same rows gave OCR 59%; the
  variety photos gave 40%. Hold out whole sessions, and add other services and rooms.
- **Labelling and model evaluation improve each other.** The readers found about a dozen label
  mistakes; precision here is a lower bound.

## Decision

- Lookup takes year and kind hints; the index admits recent titles at 100 votes; Claude's
  reader uses the screen's year and its own movie/series call
  ([ADR 0009](../decisions/0009-lookup-hints-and-recent-titles.md)).
- Leading candidate for the default strategy: **Claude Haiku on tiles**, with Opus on the whole
  photo as the accuracy reference. Not decided yet: it needs automatic TV and tile finding
  (today's finder is not precise enough), the API reader, and photos from other services and
  rooms.
- Follow-ups: fix the label gaps above; fold the per-tile and hint scoring into
  `just eval-recognizer` (this run used scratch scripts); a "which titles does this service
  carry" prior for new releases with common names.

## Cost and teardown

Local only, on the developer's Claude subscription: nothing billed. API-equivalent cost of the
Claude calls: $7.32 (300 calls, 2026-12-19) + $3.62 (225 calls, 2026-12-20) ≈ $11; at API
prices, Haiku runs cost under $0.15 per 75 photos. No cloud resources.
