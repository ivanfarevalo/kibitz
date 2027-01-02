# Kibitz annotator

A local tool for labelling TV photos for Kibitz: the TV screen's corners, a box around each
title tile, and which IMDb title each tile is. It's a development tool, separate from the
product: its own uv project, never in the production image. It reuses Kibitz's title index,
lookup, OCR adapter and text filter directly (`kibitz` is a path dependency).

## Run it

```sh
just build-index   # once: the title index powers search and OCR suggestions
just annotate      # imports <lab>/data/inbox, opens http://127.0.0.1:8010
```

`<lab>` is the lab folder `LAB_DIR` in `.env` points at (`just setup` links `.env` into every
git worktree, so they all label the same photos); unset, it's `lab/` in this checkout. With no
lab data there, the annotator stops with an error rather than starting an empty lab. See
[lab/README.md](../../lab/README.md).

1. **Add photos:** drop phone photos (HEIC or JPEG) into `<lab>/data/inbox/`, in a folder per
   service and capture (`inbox/netflix/2026-12-22_all-services/`), and click **Import inbox**
   (also runs on start). Each becomes an upright JPEG with no metadata (EXIF rotation applied;
   GPS and everything else stripped), at most 4096 px on the long edge (a TV across the room is
   small in the frame), named by the date taken, in the same folder under `<lab>/data/screens/`
   (`screens/netflix/2026-12-22_all-services/2026-12-22-001.jpg`). A few camera settings (zoom,
   exposure, ISO, brightness, time taken, phone model; never GPS) go in a file beside it,
   `2026-12-22-001.camera.json`; it isn't a label, so the photo still counts as unlabelled. Originals move to `<lab>/data/inbox/imported/`; nothing
   is deleted. The picker groups photos by folder, and a photo in a service's folder starts with
   that service.
2. **Screen:** a photo without one is pre-filled (dashed) from the nearest photo that has one
   (same folder first), tracked to where the TV is in this photo; the very first photo is
   detected from scratch (on real photos, expect to fix a corner or two there). <kbd>Enter</kbd> (or **Accept**, or dragging a corner) keeps it; it's
   never saved until you do. Or press <kbd>Q</kbd> and click the 4 corners, or <kbd>D</kbd> to
   detect them.
3. **Tiles, on the screen view:** once the screen is set (or a photo with one opens), the
   canvas shows the **screen view**: the TV flattened square-on (a homography from its 4
   corners), so boxes are true rectangles that fit tiles without catching neighbouring text.
   <kbd>S</kbd> switches between it and the photo (remembered for the next photos); on the photo,
   tiles show as their slanted outlines. **Find tiles** (<kbd>F</kbd>, also automatic once the
   screen is accepted) proposes tiles from three sources, skipping any already covered:
   - **Carried** from labelled photos of the same screen in this photo's folder (another zoom
     or angle, or rows a scroll kept), found by matching the screen's content, so shot order
     doesn't matter: label one pass of a capture and the others are pre-filled. Their titles
     come too, shown in blue with a "?" and **not saved until you accept them**: <kbd>A</kbd>
     (or **Accept carried titles**) for all, or **Accept**/**Reject** on a tile's card.
   - **Detected** rectangles on the flattened screen.
   - **Grid:** the gaps and cut-off ends of rows whose tiles share a width and spacing (a row
     with one tile borrows the spacing of the nearest labelled photo's rows).

   OCR reads the new tiles that have no carried title, from the flattened screen. Add missed tiles with <kbd>B</kbd> (drag a box). New boxes take the top
   OCR suggestion automatically when the product's own lookup is confident.
4. **Fix or confirm:** pick an OCR suggestion, search IMDb titles by name, or leave a tile
   unidentified (keep its box). A title our index lacks (new releases with few votes, under 500
   votes, TV specials): paste its imdb.com link or `tt…` ID into the search box and pick it; it's
   saved with that ID and the name you typed. Whatever you type for an untitled tile is kept as
   its `note`. **Partly visible** (<kbd>P</kbd>) marks a tile cut off by the
   screen's edge; tiles found touching the edge start marked (violet, ◐). Label a title only if
   the photo itself shows what it is: see the labelling rule in `lab/README.md`. Each title shows its year, type, IMDb rating, votes and a link to imdb.com.
   **Suggest from OCR** pre-draws a box for every confident title in the whole photo, which you
   then stretch to cover the tile.
5. **Zoom** to read small text: the mouse wheel over the photo, or a pinch anywhere on the page,
   zooms around the cursor (the
   full-resolution photo, not a blown-up preview, and in Safari too); drag an empty part of the
   photo, or hold <kbd>Space</kbd> and drag, to move around. <kbd>Z</kbd> zooms to the screen and
   stays on for the following photos (they share the spot); <kbd>0</kbd> shows the whole photo
   again; <kbd>+</kbd>/<kbd>−</kbd> step.
6. **Undo:** <kbd>Ctrl/Cmd</kbd>+<kbd>Z</kbd> (or **↶ Undo**) steps back through this photo's
   edits (boxes, titles, screen corners, partial, service, notes); <kbd>Ctrl/Cmd</kbd>+<kbd>Shift</kbd>+<kbd>Z</kbd>
   redoes. In a text box it's the box's own text undo.
7. **Saving is automatic:** a second after each edit (and when you change photo). If the server
   is down (restarting), it retries until it's back; a refresh or a new tab reopens the photo you
   were on. <kbd>Ctrl/Cmd</kbd>+<kbd>S</kbd> still saves at once.
8. **Save:** <kbd>Ctrl/Cmd</kbd>+<kbd>S</kbd>. Moving to another photo (<kbd>←</kbd>
   <kbd>→</kbd>) saves automatically. <kbd>V</kbd> selects, moves and resizes;
   <kbd>Delete</kbd> removes the selected box. Open a specific photo with `/?image=NAME`.

Pixel data stays on your machine: the server binds to 127.0.0.1 and the lab folder (`LAB_DIR`, else `lab/`) is outside git.

## Label format (schema v2)

One JSON file next to each photo; documented in `src/kibitz_annotator/labels.py`. Coordinates
are fractions (0–1) of the upright photo, origin top-left. Tiles drawn once the screen is set
also have a `screen_box`: the tile as fractions of the flattened screen, where (u, v) is the
point the homography from the unit square onto the 4 corners sends into the photo. `box` is then
the bounding box of that tile's outline in the photo. Unidentified tiles keep their boxes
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
- *Screen, carried over:* SIFT features in the room around the previous photo's screen (not the
  screen: its content changes) are matched in the new photo; a RANSAC homography moves the
  corners. Falls back to outline snapping, then to the copied corners. On 6 real photos: inlier
  ratio 0.96-0.99, pixel-accurate, ~0.4 s.
- *Screen, from scratch:* convex 4-sided, TV-shaped (aspect 1.2-2.6) outlines of at least 3% of
  the photo from two edge passes; the innermost large one wins (screen inside bezel). Real
  photos defeat it where the bezel meets a dark TV stand, hence tracking.
- *Tiles:* the screen is warped flat, rectangles come from edges and a brightness threshold,
  filtered by size, aspect and rectangularity; duplicates, rows (holding several tile-sized
  rectangles) and details inside a tile are dropped; results return in reading order.
- *Tile proposals* (`propose.py`, the **Find tiles** pipeline): carried, detected, grid. A
  labelled tile is carried only if enough SIFT matches of the flattened screens fall inside it
  and its pixels correlate with the pixels where it lands, both lightly blurred and in fine
  detail (≥ 0.6): Netflix's focused card has the same layout for every title, and interface
  badges stay put while rows scroll under them. Movements are fitted one after another
  (RANSAC), since rows scroll on their own; a movement only one tile supports passes on its title
  but not its box. On the 75 labelled Netflix photos: tiles found 81.1% → 89.1% (precision
  79.1% → 78.1%), carried titles 32 right and 0 wrong (see
  [the write-up](../../docs/experiments/2026-12-23-tile-proposals.md)). ~1.5 s a photo once the
  capture's features are cached.
- On synthetic scenes (`tests/scene.py`): screen IoU ≈ 0.99 with or without a prior shifted by
  up to 5%; 11/11 tiles, no false ones, ~35 ms. On real photos tiles are found but artwork-heavy
  ones are sometimes split into pieces: to tune against labelled photos.

**Next:** reverse image search per tile once the poster-embedding index exists.
