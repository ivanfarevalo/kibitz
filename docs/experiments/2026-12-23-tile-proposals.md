# Pre-filling tiles: carry them from other shots of the same screen, then fill each row's grid

- **Date:** 2026-12-23 · **Stage:** 1 · **Status:** done

## Hypothesis

Labelling the 2026-12-22 capture (each screen shot three ways: 1x centre, 2x centre, 2x from the
end of the couch, taken pass by pass) means drawing the same tiles and typing the same titles
three times. Two kinds of structure should remove most of that work:

1. **The same screen across shots.** On the screen flattened to a rectangle, a tile has the same
   box whatever the camera's zoom or angle. If a labelled shot of the same screen can be found
   by its content, its tiles and titles can be carried over. The shots of one screen aren't
   neighbours in the folder, so they have to be found by content, not by order.
2. **The grid.** Tiles in a row share a width and a spacing, so the tiles detection misses (dark
   artwork with faint borders, tiles cut off by the screen's edge) can be predicted from the ones
   it finds.

Carrying must never attach a wrong title, so each carried tile needs its own evidence.

## Setup

- **Dataset:** the 75 labelled Netflix photos of 2026-12-10 (755 tiles: 291 named, 464
  unidentified; 525 cut off by an edge). One scrolling session plus varied screens, so true
  "same screen, other angle" pairs are rare there: a hard test of carrying, not its best case.
- **Matching:** each screen flattened to 960×540 (grayscale, from the photo decoded at half
  size), SIFT features, ratio-tested matches, similarity transforms fitted one after another by
  RANSAC (up to 4: rows scroll on their own), zoom limited to 0.8–1.25.
- **Carrying a tile** needs ≥ 6 matches inside it, and its pixels must correlate (≥ 0.6) with the
  pixels where it lands, on the lightly blurred screen and on its fine detail (the screen minus a
  heavy blur). A movement that only one tile supports passes on the title, not the box; titles
  are matched one to one with the final tiles (IoU ≥ 0.5).
- **Grid:** rows are tiles sharing most of their height; a row's width is the one most of its
  tiles agree on (±10%); its spacing is known only when every gap between tile starts is a whole
  number of spacings (±6%). Slots are added in gaps and at the row's cut-off ends.
- **Scoring:** a proposal matches a labelled tile at IoU ≥ 0.5 on the flattened screen. For
  carrying, each photo uses only the photos before it (the order they would be labelled in).
- Code: `tools/annotator/src/kibitz_annotator/propose.py`; measured with a lab script.

## Results

| Variant | Tiles found | Whole tiles found | Precision | Proposals |
|---|---|---|---|---|
| Detection only (before) | 81.1% | 78.7% | 79.1% | 774 |
| + grid, first version | 88.5% | 81.7% | 70.5% | 947 |
| + grid, rows must agree | **89.1%** | 80.0% | 78.5% | 857 |
| + carried from earlier photos | 89.1% | 80.0% | 78.1% | 862 |

Carried titles, as each check was added:

| Check | Right | Wrong |
|---|---|---|
| ≥ 6 matches inside the tile | 34 | 82 |
| + blurred pixels correlate ≥ 0.6, one-tile movements pass only the title | 34 | 6 |
| + titles go to one tile each | 35 | 5 |
| + fine detail correlates ≥ 0.6 | **32** | **2** |

The last 2 are the right title on a grid box placed off its tile (IoU 0.31), not a wrong title.

On the unlabelled 2026-12-22 Prime capture (34 photos, rough automatic screen corners), the best
match of each first-pass photo was its 2x shot 11 photos later in 6 of 6 cases.

## What I learned

- **Matches inside a tile aren't evidence that the tile is the same.** Most wrong carries came
  from interface elements that stay put while the content changes: Netflix keeps the focus
  position fixed and scrolls the row under it, so badges and the focus outline matched at
  "no movement" while the poster beneath had changed. Comparing the pixels themselves fixed
  that, but only in fine detail: Netflix's focused card has the same composition for every
  title (a face in the middle, a dark vignette, a badge), and blurred pixels correlated at 0.69
  for two different shows.
- **A strict grid beats a clever check.** The first grid filled rows of junk boxes (pieces of the
  focused card) and guessed spacing from uneven cut-off tiles: 56 of 173 slots were real.
  Requiring a row's tiles to agree on width and spacing before trusting it: 61 of 83. A second
  check, that a slot's sides be as sharp as real tile borders, rejected most real slots: the tiles
  detection misses are exactly the ones with faint borders.
- **Measure the separation, then pick the threshold.** For every candidate carry, both checks
  were computed and compared with the labels; fine-detail correlation ≥ 0.6 kept 45 of 68 right
  carries and none of 91 wrong ones, where blurred correlation's best wrong value was 0.59.

## Decision

Keep. **Find tiles** in the annotator now proposes carried, detected and grid tiles; carried
titles are suggestions, saved only once accepted (<kbd>A</kbd>). The copy of the previous photo's
tiles is gone: with shots taken pass by pass, the previous photo is usually another screen. The
real test is labelling the 2026-12-22 capture: how much of the 2x passes arrives pre-filled.

## Cost and teardown

$0: local CPU, about 70 s for the 75-photo measurement on an M2 Air. No cloud resources.
