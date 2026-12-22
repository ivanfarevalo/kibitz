# 0010. Crop the photo to the TV before a vision model reads it

- **Status:** accepted
- **Date:** 2026-12-22

## Context

A phone photo of a TV from the couch has the screen in about 9% of the frame. Claude shrinks
images above ~1.15 megapixels, so on the whole photo each title gets few pixels: Haiku found
83.2% of titles. Tiles cropped from the screen got 91.8%, but those were hand-labelled tiles;
automatic tile proposals cover only 81% of tiles even on a known screen, and 21% on a detected
one. Automatic screen outlines from a single photo are rough (median IoU 0.74, often the bezel)
([experiment](../experiments/2026-12-22-crop-to-the-tv.md)).

## Decision

Readers get the photo cropped to the screen: `ScreenCropReader` wraps any `TextReader`, finds
the screen (`detect_screen`), crops to its bounding box plus a 3% margin at full resolution, and
maps the reader's boxes back to the photo. No screen found: the whole photo. The recognizer is
`claude-crop` in `just eval-recognizer`.

Screen detection moves from the annotator into the backend (`kibitz.adapters.screen_detect`);
the annotator imports it. OpenCV, NumPy and Pillow are declared in a `vision` dependency group,
installed by default for development and CI and left out of the production image, like the OCR
group, until the API needs them.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Whole photo | Simplest | 83.2% found; the TV gets ~9% of the pixels |
| **Crop to the detected screen** | 88.0% found, cheaper per photo; tolerates rough outlines | Needs OpenCV; a wrong outline can cut titles off (the margin and the fallback limit this) |
| Tiles from automatic proposals | Each tile enlarged; junk proposals rejected by the model | 77.7% found: missing proposals can't be recovered |
| Labelled tiles | 91.8% found | Needs boxes a recognizer doesn't have |
| Flatten the screen before reading | Undoes perspective | Needs a precise outline, which single-photo detection doesn't give |

## Consequences

- Easier: every reader (Claude via the CLI now, the Anthropic API reader later) gets the crop
  for free. In the app, an on-screen guide the user lines up with the TV can provide the crop
  directly (88.7% with the labelled outline), so detection becomes a fallback.
- Harder: OpenCV is now part of the backend's development environment (it was already installed
  through RapidOCR); the API image stays without it until a deployed recognizer needs it.
- Measure: recall and precision of `claude-crop` against `claude-cli` on each new service and
  zoom level; how often no screen is found; whether a learned screen detector changes the crop.
