# Can artwork plus OCR identify titles without a large model on every scan?

- **Date:** 2026-12-21 · **Stage:** 1 · **Status:** planned

## Where this comes from

Notes from 2026-12-21, after the [75-photo Netflix experiment](2026-12-20-recognition-on-netflix-photos.md):

- **OCR works on plain titles but fails on stylised, custom title art,** and on its own it can't
  tell same-name titles apart (*Love* 2015 film vs 2016 series).
- **Opus identifies titles by recognising them, not by reading.** It uses the artwork, cast and
  context, well enough to catch labelling mistakes. Opus (or Sonnet) on every scan is too
  expensive for the app, so the goal is a cheaper step in between.
- **Idea:** score each candidate title from several kinds of evidence, each counting only when
  it's present:
  - **OCR text:** if OCR reads nothing, it simply adds nothing.
  - **Artwork similarity:** an image embedding of the tile, compared with precomputed embeddings
    of each title's artwork, stored in a vector index (like the IMDb index, a vote threshold
    picks which titles go in).
  - **Year and kind hints:** from the screen ("Show", "2018"), or asked of the user.
- **Alternatives considered:** reverse image search on the tile; asking the user "show or
  movie?" or which year.

## Hypothesis

1. Image embeddings of a tile, searched against a gallery of each title's artwork, put the right
   title in the top 5 for most tiles, including stylised ones that OCR can't read.
2. Combining OCR and artwork scores beats either alone, and settles most same-name cases.
3. A cascade (local OCR + artwork first, Haiku only on unsure tiles) gets close to Haiku-on-tiles
   accuracy (91.8% found / 94.3% right) at a fraction of the calls.

## Design

### Evidence and scoring

For each tile, candidates come from two sources:

- **OCR → title lookup,** keeping the top few rather than one, so same-name titles stay in play.
- **Image nearest neighbours in the vector index** (top k).

Each candidate gets a score from whatever evidence is present:

- text similarity (if OCR read anything)
- image similarity
- year/kind hint match
- popularity

First version: a hand-weighted sum. Then a small learned ranker (logistic regression) trained
on labelled tiles, cross-validated by photo session so a scrolling session never sits on both
sides. Decision thresholds live in `MatchPolicy`; precision over recall still rules. When
the top two candidates are close, the answer is "unsure": in the app, either a fallback or a
question to the user.

### Two ways to use artwork

- **Rerank OCR's candidates.** When OCR gives a name, compare the tile only with those few
  candidates' images. This settles "which *Love*" without a big index, and images can be
  fetched on demand and cached.
- **Search the full gallery.** When OCR reads nothing (stylised title art), search a vector
  index of the whole gallery.

### The gallery

- **Source:** TMDB's API has posters, backdrops (wide art) and **logos** (the stylised title art
  itself) per title, keyed by IMDb ID. IMDb's datasets have no images. TMDB is free for
  non-commercial use with attribution; check the terms before storing images.
- **Several images per title:** streaming tiles are usually wide key art, not the theatrical
  poster, and Netflix even shows different artwork to different users. A portrait-poster-only
  gallery will match poorly.
- **Size:** start with every labelled title, all their same-name titles (the hard cases), and
  the top ~5,000 by votes as distractors. Grow it if retrieval holds up. As a rough guide,
  100k images × 768 dimensions × 2 bytes is about 150 MB.
- **Later:** confirmed scans can add real tile crops to the gallery, a feedback loop for
  variant artwork.

### Models to compare

| Model | Why |
|---|---|
| CLIP ViT-B/32 or B/16 (open_clip) | Baseline; image and text in one space |
| SigLIP 2 (base) | Stronger image-text model; can also score "artwork of *Love* (2016)" text prompts |
| DINOv2 (small/base) | Strong at image-to-image matching, no text |

Run them on the Mac (CPU/MPS) and the RTX 3070, timing each tile. Running on the phone
(ONNX/WebGPU) is a later question.

### Cascade

| Tier | What | Cost per tile |
|---|---|---|
| 1 | OCR + artwork + hints, local | ~$0 |
| 2 | Haiku on the unsure tiles only | ~$0.0003 (a photo is ~$0.0013 for ~4–10 tiles) |
| 3 | Opus | Evaluation and label checking only |
| — | Ask the user, when tier 1 or 2 ends in a same-name tie | UX cost |

### Ideas judged and parked

- **Reverse image search:** Bing's visual search API was retired in 2025, and Google Cloud
  Vision web detection costs about $3.50 per 1,000 images. That's more per tile than Haiku per
  photo, and it brings rate limits and terms questions. Not worth it.
- **Asking "show or movie?" every time:** too much friction. Ask only on a real tie, by showing
  the two candidates ("*Love* (2016 series) or *Love* (2015 film)?").

## Setup (planned)

- **Test set:** the 291 labelled title tiles (75 Netflix photos), later the Prime, Disney+ and
  Max photos. Tiles are cut from the photos with the labelled boxes, then with automatic tiles.
- **Metrics:**
  - retrieval: top-1 / top-5 accuracy, and accuracy on same-name titles
  - end to end: recall and precision, as in `just eval-recognizer`
  - % of tiles settled at tier 1, cost per photo, p50 latency
- **Baselines:** per-tile OCR (48% / 66%); Haiku on tiles with hints (91.8% / 94.3%).

## Needs approval before starting

- A TMDB API key (the developer creates it; stored in `.env`, never committed).
- New dependencies: an embedding model library (`open_clip_torch` or `transformers`) and a
  vector index (`sqlite-vec` or FAISS), in a lab-only dependency group.
- Image storage: the gallery lives in `lab/data/` (gitignored); check TMDB's terms on caching.

## Results

Not run yet.

## What I learned

—

## Decision

—

## Cost and teardown

Expected: local only. TMDB API free; embedding runs on the Mac and the RTX 3070; Haiku calls on
the developer's subscription.
