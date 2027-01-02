# 0007. A custom annotator, with tile boxes and screen corners from day one

- **Status:** accepted
- **Date:** 2026-12-10

## Context

The evaluation harness ([ADR 0006](0006-recognition-interfaces-and-metrics.md)) needs labelled TV
photos, and the v1 label format listed only IMDb IDs. Looking up IDs by hand is tedious, and
later stages need more: tile boxes for AR placement (Stage 6) and for training or distilling
models (Stage 5), and the screen outline to undo perspective. Phone photos also arrive as HEIC,
stored sideways (EXIF rotation) and carrying GPS location.

## Decision

- **A small custom labelling tool,** `tools/annotator/`: its own uv project in this repo, not
  part of the product or its image. It imports `kibitz` as a path dependency to reuse the title
  index, lookup, OCR adapter and UI-text filter. A FastAPI server on 127.0.0.1 serves one canvas
  page (plain ES modules).
- **Model-assisted labelling:** a new tile box runs OCR and the lookup, and a confident match is
  assigned automatically. Ranked suggestions (with the alias that matched), IMDb search,
  "Suggest from OCR" for the whole photo, and IMDb details with a link support fast checking.
- **Label schema v2,** a superset of v1: optional `box` per title; `unidentified` tiles (box,
  no ID); `screen.corners` (4 points, TL/TR/BR/BL); `schema_version`; `updated_at`. All
  coordinates are 0–1 fractions of the upright photo. The harness is unchanged and still reads v1.
- **An inbox:** raw photos are converted on import to upright, metadata-free JPEGs (≤ 4096 px; raised from 2048 once real photos showed the TV filling under half the frame),
  named by date; originals are kept.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Label Studio / CVAT | Mature box tools | No IMDb lookup or OCR pre-fill without custom backends; export conversion; extra service |
| Hand-written JSON (v1) | Nothing to build | Slow, no boxes, error-prone IDs |
| A separate repository | Fully decoupled | Would need to vendor or publish `kibitz` to reuse the index and OCR; schema could drift |
| **Custom tool in this repo** | Exact format, pre-fill from the product's own pipeline, versioned with the harness | Code to maintain (~1 day to build) |

## Consequences

- Labelling throughput depends mostly on OCR pre-fill quality, which is itself what's being
  measured; the wrong-match list and manual search cover its misses.
- Boxes and screen corners accumulate from the first photo, ready for localization metrics and
  model training.
- Added 2026-12-10: deterministic screen and tile detection (OpenCV). The screen is pre-filled
  from the nearest photo that has one and refined by detection (saved only once accepted); tiles
  are found inside the flattened screen. Added 2026-12-11: folders (`inbox/netflix/` becomes
  `screens/netflix/`; photo names are paths), and carry-over by feature tracking (SIFT and a
  RANSAC homography on the room around the screen), since outline finding failed on real
  photos. A `partial` flag on tiles (cut off by the screen's edge; pre-set by the tile finder),
  additive, so existing labels read as fully visible. Added 2026-12-22: a capture folder under
  each service (`screens/prime/2026-12-22_all-services/`), and an allow-listed
  `<photo>.camera.json` written on import (zoom, exposure, ISO, brightness, time, phone; never
  GPS), kept out of the label so a photo is labelled only once someone labels it. Added
  2026-12-23: tile proposals replace the copy of the previous photo's tiles: tiles and titles are
  carried from labelled photos of the same screen found by content (the shots of one screen are
  not consecutive), then detection, then each row's grid filled in. Carried titles are
  suggestions, saved only once accepted; the label schema is unchanged. Added 2026-12-12: tiles are drawn on the
  screen flattened by a homography (a "screen view"), since boxes drawn on a slanted photo caught
  neighbouring text; each tile gains an optional `screen_box` (fractions of the flattened screen),
  with `box` derived from it, so the schema stays additive and readers of `box` are unaffected.
  Screen boxes don't move with the camera, so each new photo is seeded with the previous photo's
  tiles and partial flags; OCR reads tiles from the flattened screen. Next: reverse image search
  per tile once the poster-embedding index exists.
