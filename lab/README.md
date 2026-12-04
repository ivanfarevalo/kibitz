# Recognition lab

Experiments for Stage 1: which way of recognising titles on a TV actually works? Lab code may be
rough and can use heavy dependencies (torch, model SDKs); it gets its own `pyproject.toml` when
the first experiment lands, so the app image stays lean. Winning approaches graduate into
`backend/` as adapters behind the `Recognizer` port ([ADR 0004](../docs/decisions/0004-pluggable-recognizers-and-one-eval.md)).

Each experiment gets a dated folder in `lab/experiments/` (`YYYY-MM-DD_short-name/`), created
by `/bunko` with `src/`, `configs/`, `data/`, `runs/`, `results/`, `report/` and `notes/`.
`data/` and `runs/` are gitignored; code, configs, small results and the report are committed.
The outcome is also summarised in `docs/experiments/`.

## Dataset: start capturing now

Raw media stays out of git in `lab/data/` (gitignored; moves to S3 later).

```
lab/data/screens/
  2026-12-01-netflix-home-01.jpg
  2026-12-01-netflix-home-01.json
lab/data/clips/
  2026-12-01-prime-browse-01.mp4
  2026-12-01-prime-browse-01.json
```

Sidecar label (one per photo or clip):

```json
{
  "service": "netflix",
  "device": "iphone",
  "notes": "evening, lamp glare top-left",
  "titles": [
    {"imdb_id": "tt0903747", "title": "Breaking Bad"},
    {"imdb_id": "tt4574334", "title": "Stranger Things"}
  ]
}
```

List only titles a person can read or recognise in the image. For clips, label the titles that
appear at any point.

**Capture checklist.** Aim for 30+ photos and 5+ short clips (10–20 s of scrolling):

- Services: Netflix, Prime Video, Disney+, Max (plus any others you use)
- Screens: home rows, a focused tile with the big title art, search results, genre pages
- Conditions: straight on and at an angle, near and far, lights on and off, some glare
- Hold the phone the way you would really use the app; don't stage perfect shots
