# Crop to the TV or split into tiles, with what code can find on its own

- **Date:** 2026-12-22 · **Stage:** 1 · **Status:** done

## Hypothesis

On 2026-12-20, Haiku read 91.8% of titles from a numbered sheet of tiles but only 83.2% from the
whole photo. Those tiles were the **hand-labelled** ones, which a real recognizer doesn't have.

1. Most of the tiles' gain comes from resolution: the TV fills a small part of a phone photo,
   and Claude shrinks large images. Cropping to the TV alone should recover most of it.
2. A rough, automatically detected outline is good enough for a crop, because a few extra
   pixels of bezel don't hurt reading.
3. Automatic tile proposals will lose titles the detector never proposes.

## Setup

- **Dataset:** the same 75 Netflix photos and labels as on
  [2026-12-20](2026-12-20-recognition-on-netflix-photos.md) (291 title labels; 078 scored as
  *Legend of the Sword*). Index: the 2026-12-20 build (103.1k titles).
- **Reader:** Claude Haiku 5.5 via `claude -p` (ADR 0008), the same prompts as 2026-12-20, with
  year and kind hints (screen year, screen or known kind; ADR 0009).
- **Variants:**
  - *Crop to the detected screen:* `detect_screen` (OpenCV outlines, no tracking) on each photo,
    the bounding box of the outline plus 3% each side, at full resolution; the whole photo when
    no outline is found.
  - *Crop to the labelled screen:* the same, from the labelled corners. It stands in for an
    on-screen guide that the user lines up with the TV.
  - *Auto tiles:* `detect_tiles` on the labelled screen, cropped, enlarged 1.9x and numbered on
    one sheet; Haiku reads each tile and leaves non-titles empty.
  - Whole photo and labelled tiles: the 2026-12-20 answers, rescored on the same index.
- MacBook Air M2 (8 GB). Timings per call (including Claude Code start-up) from 10 photos run
  one at a time; the rest ran three at a time.

## Results

| Haiku 5.5 on | Recall | Precision | p50 per call | API-equivalent cost per photo |
|---|---|---|---|---|
| Whole photo (2026-12-20) | 83.2% (242/291) | 93.4% | 9.7 s* | $0.0018 |
| **Crop to the detected screen** | **88.0%** (256/291) | **94.8%** | 7.7 s | $0.0014 |
| Crop to the labelled screen | 88.7% (258/291) | 94.9% | 6.6 s | $0.0011 |
| Auto tiles on the labelled screen | 77.7% (226/291) | 95.4% | 6.7 s | $0.0013 |
| Labelled tiles (2026-12-20) | 91.8% (267/291) | 94.3% | 8.6 s* | $0.0013 |

\* measured on 2026-12-20, when latency was about double the day before.

Through the harness (`just eval-recognizer claude-crop`, new recognizer, new answers):
88.3% recall (257/291), 95.2% precision (13 wrong), p50 7.3 s, p95 9.0 s, $0.0014 per photo,
0 errors: the same as the scripted run within run-to-run variation (the harness scores 078 by
its label, *King Arthur* 2004).

- **The TV is small in the photo:** a median of 9% of the frame. Cropped at full resolution it
  is about 1400×850 pixels, under Claude's size limit, so nothing is shrunk.
- **Screen detection from one photo is rough:** 0 of 75 outlines precise (IoU ≥ 0.9), 54 rough,
  21 missed; median IoU 0.74. Outlines are mostly too big (bezel or stand: 32 larger, 25 about
  right, 1 smaller, 17 none found). The crop doesn't mind: detected 88.0% vs labelled 88.7%.
- **Where an outline was found (58 photos), the crop lifted recall from 81.7% to 88.8%.** The
  17 photos with none were already easy as whole photos (88.1%) and fell back to them.
- **Tile proposals cap recall.** On the labelled screen the tile detector proposes 10.3 boxes a
  photo, covering 81% of the labelled tiles (79% of proposals are real tiles); on the detected
  screen it covers 21%. Haiku judged proposals well (95.4% precision, the best here) but can't
  read tiles that were never proposed.
- **Crop vs labelled tiles:** 14 titles found only with labelled tiles (5 on partly visible
  tiles), 3 only with the crop.

## What I learned

- **Most of the tiles' advantage was pixels, not separation.** A plain crop got Haiku from
  83.2% to 88.0% with fewer wrong matches and a lower cost; labelled tiles add 3–4 points more.
- **Deterministic geometry is enough when the task tolerates error.** A rough outline is a bad
  input for flattening and tile finding, but a fine input for a crop. Match the precision of a
  component to what the next step needs.
- **Proposals plus a judge works only if proposals have recall.** The model rejected junk
  proposals well; missing proposals are unrecoverable. Recall must come first in a cascade.
- **The product can make the hard part free.** An on-screen guide the user lines up with the TV
  gives the crop (88.7%) without any detection.

## Decision

- New recognizer `claude-crop`: find the screen, crop to it with a margin (the whole photo if
  none), read with Claude, look up with hints
  ([ADR 0010](../decisions/0010-crop-to-the-screen-before-reading.md)).
- Tiles wait for better tile proposals (a learned detector, artwork matching, or Claude finding
  tiles itself). Next: the same comparison on Prime, Disney+ and Max photos at 1x and 2x zoom.

## Cost and teardown

Local only, on the developer's Claude subscription: nothing billed. API-equivalent cost: about
$0.29 for the 225 Haiku calls of the comparison, plus $0.11 for the harness run. No cloud
resources.
