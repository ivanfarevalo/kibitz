# Recognition lab

**Where the data lives:** photos, labels and experiments are outside git, in the folder
`LAB_DIR` in `.env` points at. `just setup` links `.env` into every git worktree (and a
post-checkout hook does it for new ones), so all checkouts share one lab. Unset, it's this `lab/`
folder, ignored by git. The tools stop with an error if the lab has no `data/` folder. Layout:

```
<lab>/data/screens/<service>/<capture>/   photos, JSON labels, .camera.json settings
<lab>/data/inbox/<service>/<capture>/     photos waiting to be imported
<lab>/data/clips/<service>/<capture>/     short videos (not imported; frames come later)
<lab>/data/label-backups/       label copies made before bulk edits
<lab>/experiments/<date>_<name>/  src/, runs/, results/, report/, notes/, PLAN.md, README.md
<lab>/experiments/scratch/runs/ runs that belong to no experiment
```

Each experiment saves the labels its numbers came from in its `results/`. Public summaries go in
[docs/experiments/](../docs/experiments/).

Experiments for Stage 1: which way of recognising titles on a TV actually works? Lab code may be
rough and can use heavy dependencies (torch, model SDKs); it gets its own `pyproject.toml` when
the first experiment lands, so the app image stays lean. Winning approaches graduate into
`backend/` as adapters behind the `Recognizer` port ([ADR 0004](../docs/decisions/0004-pluggable-recognizers-and-one-eval.md)).

## Scoring recognizers

```sh
just eval-recognizer oracle   # sanity check: must score precision 100%, recall 100%
just eval-recognizer null     # sanity check: recall 0%, precision n/a
just eval-recognizer rapidocr # OCR baseline: RapidOCR (CPU) -> UI-text filter -> title lookup
just eval-recognizer claude-cli  # Claude reads the titles (claude -p, your subscription) -> lookup
just eval-recognizer claude-crop # the same on the photo cropped to the TV (ADR 0010)
```

`claude-cli` needs the Claude Code CLI signed in to your subscription; it's for development only
(ADR 0008). Pick the model with `VISION_MODEL` (default `claude-opus-5-5`), and the account
with `VISION_CLAUDE_CONFIG_DIR` (a Claude Code config folder, e.g. `~/.claude-w` for a second
subscription; unset: the CLI's default sign-in). Its cost column is the
API-equivalent cost, not a charge on a subscription. On the same 3 synthetic frames, all found
10/10 titles with 0 wrong: RapidOCR ~0.5 s and free; Opus 5.5 ~6.8 s and ~$0.023 per frame;
Haiku 5.5 (`VISION_MODEL=claude-haiku-5-5`) ~4.4 s and ~$0.0008 per frame.
`claude-crop` crops the photo to the TV first (OpenCV screen detection, whole photo if none
found): on 75 Netflix photos, Haiku 88.3% recall / 95.2% precision vs 83.2% / 93.4% on the
whole photo, ~$0.0014 per photo ([write-up](../docs/experiments/2026-12-22-crop-to-the-tv.md)).

`rapidocr` needs the title index (`just build-index`); its models ship with the package, so it
runs offline. On 3 synthetic frames (flat rendered text, 2026-12-10) it found 10/10 titles with
0 wrong at ~0.5 s per frame. Real TV photos are the real test.

Each run prints precision, recall, wrong and missed titles (overall and per service), a
confidence-threshold sweep, latency and cost, and saves a full JSON report to
`<lab>/experiments/<name>/runs/` (`--experiment NAME`; default `scratch`).
Review the listed wrong matches: some will be real titles the label forgot, so fix the label.
New recognizers (an Anthropic API reader next) are added to the registry in
`backend/src/kibitz/evaluation/__main__.py` as their adapters land.
[ADR 0006](../docs/decisions/0006-recognition-interfaces-and-metrics.md) defines the metrics.

## Dataset: capture and label

Label with the annotator ([tools/annotator](../tools/annotator/README.md), ADR 0007):

```sh
just annotate   # drop phone photos into <lab>/data/inbox/ first; opens http://127.0.0.1:8010
```

It imports photos (HEIC/JPEG → upright JPEG, metadata and GPS stripped) into
`<lab>/data/screens/`. A few camera settings are kept beside each photo in
`<name>.camera.json`, from an allow-list (never GPS): `focal_length_35mm` (26 is 1x and 52 is 2x
on an iPhone's main camera), `exposure_s`, `iso`, `brightness_ev` (below 0 is a dim room),
`taken_at`, `utc_offset`, `make`, `model`, `lens`, `focal_length_mm`, `f_number`. Labelling
writes one JSON label next to each photo:

```json
{
  "schema_version": 2,
  "service": "netflix",
  "notes": "evening, lamp glare top-left",
  "screen": {"corners": [[0.08, 0.12], [0.93, 0.10], [0.95, 0.88], [0.06, 0.90]]},
  "titles": [
    {"imdb_id": "tt4574334", "title": "Stranger Things", "box": {"x": 0.12, "y": 0.41, "w": 0.18, "h": 0.06},
     "screen_box": {"x": 0.07, "y": 0.36, "w": 0.21, "h": 0.07}}
  ],
  "unidentified": [
    {"box": {"x": 0.50, "y": 0.41, "w": 0.18, "h": 0.06}, "note": "too blurry"},
    {"box": {"x": 0.12, "y": 0.86, "w": 0.18, "h": 0.04}, "partial": true}
  ]
}
```

- **Screen:** the TV's 4 corners (top-left, top-right, bottom-right, bottom-left). Pre-filled from
  the previous photo and tracked to where the TV is now; press Enter to accept.
- **Folders:** a folder per service, then one per capture (a photo session with one purpose:
  `screens/netflix/2026-12-10_netflix-session/`, `screens/prime/2026-12-22_all-services/`). The
  top folder sets the service; the eval harness searches subfolders, names samples by path
  (`netflix/2026-12-10_netflix-session/2026-12-10-001`) and scores each folder too, so a
  capture can be read on its own.
- **Titles:** a box around every tile you can identify, with its IMDb title. Find tiles proposes
  the boxes and OCR suggests titles; you confirm or fix. Titles missing from our index still get
  their real IMDb ID (paste the imdb.com link): the harness then counts them as misses, which is
  the truth about what the product can show.
- **Unidentified:** tiles you can see but can't name. Keep them, don't delete them: they still
  count as tiles for tuning the tile finder, and if a recognizer names one, the wrong-match list
  in its report shows it for review.
- **Partial** (`"partial": true`, on titles or unidentified tiles): cut off by the screen's edge,
  like Netflix's next row peeking in. Tiles found touching the edge start marked; <kbd>P</kbd>
  toggles. Lets results be split into fully and partly visible tiles.

**The labelling rule:** label a tile with its title only if someone looking at *this photo* could
tell what it is (artwork or partial text count; checking the TV or remembering doesn't). The
harness counts any title a recognizer reports that isn't in `titles` as a wrong match, so leave
nothing identifiable unlabelled, and label nothing that isn't identifiable. Delete only boxes that
aren't tiles (pieces of a poster, text, buttons) and duplicates.

Coordinates are fractions (0–1) of the photo, except `screen_box`: the same tile as fractions of
the screen flattened to a rectangle (the annotator draws tiles there, then derives `box`). The
harness scores `titles[].imdb_id`; boxes and corners are for later stages (AR placement, model
training).

**Capture checklist.** Aim for 30+ photos (10 is enough for a first signal) and, later, a few
short clips:

- Services: Netflix, Prime Video, Disney+, Max (plus any others you use)
- Screens: home rows, a focused tile with the big title art, search results, genre pages
- Conditions: straight on and at an angle, near and far, lights on and off, some glare
- Take them with your phone from the couch, the way you'd really use the app; no screenshots
