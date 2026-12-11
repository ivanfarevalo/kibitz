# Kibitz annotator

A local tool for labelling TV photos for Kibitz: the TV screen's corners, a box around each
title tile, and which IMDb title each tile is. It's a development tool, separate from the
product: its own uv project, never in the production image. It reuses Kibitz's title index,
lookup, OCR adapter and text filter directly (`kibitz` is a path dependency).

## Run it

```sh
just build-index   # once: the title index powers search and OCR suggestions
just annotate      # imports lab/data/inbox, opens http://127.0.0.1:8010
```

1. **Add photos:** drop phone photos (HEIC or JPEG) into `lab/data/inbox/` and click
   **Import inbox** (also runs on start). Each becomes an upright JPEG with no metadata (EXIF
   rotation applied; GPS and everything else stripped), at most 2048 px on the long edge, named
   by the date taken (`2026-12-12-001.jpg`), in `lab/data/screens/`. Originals move to
   `lab/data/inbox/imported/`; nothing is deleted.
2. **Screen:** a photo without one is pre-filled (dashed) from the nearest photo that has one,
   then snapped to the real outline nearby by the screen detector; the very first photo is
   detected from scratch. <kbd>Enter</kbd> (or **Accept**, or dragging a corner) keeps it; it's
   never saved until you do. Or press <kbd>Q</kbd> and click the 4 corners, or <kbd>D</kbd> to
   detect them.
3. **Tiles:** once the screen is set, **Find tiles** (<kbd>F</kbd>, also automatic) proposes a
   box for every tile rectangle inside it; OCR then reads each one. Add missed tiles with
   <kbd>B</kbd> (drag a box). New boxes take the top OCR suggestion automatically when the
   product's own lookup is confident.
4. **Fix or confirm:** pick an OCR suggestion, search IMDb titles by name, or leave a tile
   unidentified. Each title shows its year, type, IMDb rating, votes and a link to imdb.com.
   **Suggest from OCR** pre-draws a box for every confident title in the whole photo, which you
   then stretch to cover the tile.
5. **Save:** <kbd>Ctrl/Cmd</kbd>+<kbd>S</kbd>. Moving to another photo (<kbd>←</kbd>
   <kbd>→</kbd>) saves automatically. <kbd>V</kbd> selects, moves and resizes;
   <kbd>Delete</kbd> removes the selected box. Open a specific photo with `/?image=NAME`.

Pixel data stays on your machine: the server binds to 127.0.0.1 and `lab/data/` is gitignored.

## Label format (schema v2)

One JSON file next to each photo; documented in `src/kibitz_annotator/labels.py`. Coordinates
are fractions (0–1) of the upright photo, origin top-left. Unidentified tiles keep their boxes
(training data for a tile detector) without counting in title precision/recall. The evaluation
harness reads `service` and `titles[].imdb_id` and ignores the rest, so v1 labels still work.

## Develop

```sh
just check-annotator   # ruff, pyright, pytest (runs real OCR on rendered images, offline)
```

`src/kibitz_annotator/`: `app.py` (HTTP API + static UI), `labels.py` (schema, atomic save),
`images.py` (inbox import, cropping), `suggest.py` (OCR, search, title details), `static/`
(one canvas page, plain ES modules, no build step).

**Detectors** (`detect.py`, OpenCV, no learned model):
- *Screen:* convex 4-sided outlines from two edge passes (one sensitive enough for a dark UI on a
  black bezel). Near a prior, the candidates overlapping it are kept and the innermost wins (the
  screen inside the bezel); a prior with nothing nearby returns no guess.
- *Tiles:* the screen is warped flat, rectangles come from edges and a brightness threshold,
  filtered by size, aspect and rectangularity; duplicates, rows (holding several tile-sized
  rectangles) and details inside a tile are dropped; results return in reading order.
- On synthetic scenes (`tests/scene.py`): screen IoU ≈ 0.99 with or without a prior shifted by
  up to 5%; 11/11 tiles, no false ones, ~35 ms. Real photos will need tuning: label a few and
  compare what it proposes with what you keep.

**Next:** reverse image search per tile once the poster-embedding index exists.
