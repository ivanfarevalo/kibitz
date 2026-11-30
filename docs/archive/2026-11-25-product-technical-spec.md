# Kibitz — Product & Technical Spec

Nov 25, 2026 · @Ivan Arevalo

## Overview

We are building a phone web app: point the camera at the TV while browsing a streaming service and see IMDb and Rotten Tomatoes scores for the titles on screen, with no typing.

**Problem.** Streaming menus show a poster and a title but no trustworthy rating. Checking each title means opening IMDb and typing its name, which is slow enough that browsing stalls.

**Scope.** A personal and showcase project for me and a few friends. Not commercial, not on an app store. That scope is what makes self-hosted IMDb data and OMDb's Rotten Tomatoes scores acceptable.

**v1 success criteria**

- Pointed at a Netflix row on a TV, the app shows the correct title and IMDb score for at least 4 of 5 visible titles.
- A new title appears in the list within about 2 seconds of entering the frame.
- A title seen before shows its scores instantly (cached).
- Friends can use it by opening a link on their phone, no install.
- It runs within free tiers (hosting, OMDb, TMDb).

## Landscape

Camera-to-ratings apps already exist on iOS; what they lack is a live overlay that follows the screen, which is our angle.

| Product | Type | What it does | Gap we fill |
| --- | --- | --- | --- |
| [IMDOVA](https://apps.apple.com/us/app/-/id6741938488) | iOS app | Scan any screen, IMDb + RT + Metacritic; $2.99/mo | Scan-then-results, no live overlay |
| [Movie Vision](https://apps.apple.com/us/app/-/id6450885975) | iOS app | Point and scan a title for ratings | Same |
| [StreamRate](https://apps.apple.com/ca/app/streamrate/id6758108072) | iOS app | OCR the screen, ratings as a list | Same |
| [FlixMonkey](https://addons.mozilla.org/firefox/addon/flixmonkey/), SVODEX | Browser extensions | Badges on Netflix thumbnails on desktop | Desktop only, not the living-room TV |

IMDb has asked at least one app ([ReelTime](https://techcrunch.com/2022/09/12/movie-and-tv-app-reeltime-helps-you-track-your-viewing-check-ratings-and-more)) to remove its ratings; keeping this non-commercial is deliberate.

## Features and UX

v1 ships two display modes over the same live camera view; List mode is built first because it tolerates scan lag.

### List mode (build first)

A translucent panel docked on the left of the camera view, about 40% of the width.

- Each row: title, year, IMDb score, RT critic score.
- New titles append at the bottom and push older rows up; max 8 rows, the oldest fades out.
- Deduplicated: a title already in the list is not added again, only marked as seen.
- Rows for titles in the current frame are highlighted; titles that scrolled off the TV dim.
- Scores are colour-coded: IMDb ≥ 7.5 or RT ≥ 75% green, IMDb 6–7.4 or RT 50–74% yellow, below that red.
- Tap a row to expand: genre, runtime, one-line plot, links to IMDb and RT.

### AR-style mode (toggle)

- A small badge (IMDb · RT) drawn on top of each detected title at its on-screen position.
- Positions refresh with each scan (about once a second).
- Between scans, badges shift with phone tilt using motion sensors, to hide drift.
- Low-confidence matches are not drawn.

### Shared UI

- Full-screen rear camera, mode toggle (List / AR), pause button that freezes the frame and list.
- "Clear list" button and a small status dot (scanning, offline, error).
- First-run screen asking for camera permission with one line on why.

### Out of scope for v1

- Accounts, watchlists, recommendations, sharing.
- Streaming availability ("where to watch").
- Native app and true AR tracking.
- Non-English titles.

## Platform decision

v1 is a web app with a Python backend; a native Swift app is a possible v2 that reuses the same backend.

|  | Web app (v1) | Native Swift (possible v2) |
| --- | --- | --- |
| Phone tracking | None. Badges stay put when the phone moves until the next scan | ARKit fuses camera + motion sensors at 60 fps; badges stay locked |
| TV scrolling | Re-scan each round trip, about 0.5–2 s | On-device Vision OCR, several scans per second |
| OCR runs on | Server | Phone (Neural Engine) |
| Cost to share | Free: send a link | $99/yr Apple developer account for TestFlight |
| Needs a Mac | No | Yes (Xcode) |
| Main language | Python + a little JavaScript | Swift + Python backend |

**Why no AR in the browser.** iOS Safari does not support WebXR, and every iPhone browser, Chrome included, must use Safari's WebKit engine. Chrome on Android does support WebXR AR.

**What carries over.** Title matching, ratings data and caching all live in the backend, so a v2 swaps only the phone side.

## Architecture

The phone only captures frames and draws results; recognition, matching and ratings all live in the Python backend, the part a native v2 would reuse.

&#91;embedded content: system architecture · phone, backend, data\]

Each scan enters at the top, runs down through the backend and returns along the bottom: frame in, OCR, match against the local title index, attach scores, JSON back to the renderer. OCR is highlighted because it dominates latency and accuracy.

## Data sources

IMDb scores come from our own copy of IMDb's free datasets (unlimited); only Rotten Tomatoes scores hit a rate-limited API, and every result is cached.

| Source | Gives us | Access | Limit | Role |
| --- | --- | --- | --- | --- |
| [IMDb non-commercial datasets](https://developer.imdb.com/non-commercial-datasets) | `title.basics` (titles, year, type), `title.ratings` (score, votes), `title.akas` (alt titles) | Download from datasets.imdbws.com, refreshed daily | None (self-hosted) | Primary title index + IMDb score |
| [OMDb API](https://www.omdbapi.com/) | RT critic %, Metacritic, plot, runtime, by IMDb ID | Free API key | 1,000 requests/day | RT score + details, cached 7 days |
| [TMDb API](https://developer.themoviedb.org/) | Fuzzy search, posters, IMDb ID mapping | Free API key | About 40 requests / 10 s | Fallback matcher when local search is unsure |
| [Agregarr ratings](https://agregarr-docs.pages.dev/docs/imdb-ratings) | IMDb score by ID, 100 IDs per call | No key | Unstated | Optional backup if the local copy is down |
| Unofficial RT scrapers (e.g. rottentomatoes-python) | RT critic + audience | No key | Breaks when RT's site changes | Backup only; audience score later |

**Filtering the IMDb data.** Keep only `movie`, `tvSeries`, `tvMiniSeries` and `tvMovie` with at least 500 votes. This cuts roughly 11 million rows to a few hundred thousand, small enough for SQLite on a free host.

**Caching rule.** Once a title is resolved, its IMDb ID, scores and details are stored. OMDb is called at most once per title per 7 days, so 1,000 requests a day covers far more titles than a few users will ever scan.

## Backend spec

One FastAPI service exposes a `/scan` endpoint that turns a camera frame into matched titles with scores and positions; everything else supports it.

### Stack

- Python 3.12, FastAPI + Uvicorn
- OCR: `rapidocr-onnxruntime` (CPU, no GPU needed); EasyOCR as a swap-in
- Fuzzy matching: `rapidfuzz`
- Storage: SQLite with an FTS5 index on titles
- HTTP: `httpx` (async) for OMDb and TMDb; Pillow for images
- Config via env vars: `OMDB_API_KEY`, `TMDB_API_KEY`, `DB_PATH`

### Project layout

```
backend/
  app/
    main.py          # FastAPI app, routes
    ocr.py           # OCR wrapper + text filtering
    matcher.py       # normalise, candidate search, scoring
    ratings.py       # local IMDb lookup, OMDb client + cache
    db.py            # SQLite connection, schema
    models.py        # Pydantic request/response models
  scripts/
    build_imdb_db.py # download + filter datasets, build SQLite + FTS
  tests/
    fixtures/        # real TV photos + expected titles
  requirements.txt
frontend/
  index.html, app.js, styles.css
```

### Endpoints

| Method | Path | Input | Returns |
| --- | --- | --- | --- |
| GET | `/health` | – | `{status, db_rows, db_built_at}` |
| GET | `/lookup` | `title`, optional `year` | Best match + ratings, or 404 |
| POST | `/scan` | Multipart JPEG, long edge ≤ 1280 px | Matched titles with boxes and ratings |
| GET | `/title/{imdb_id}` | – | Full details for the expanded row |

`/scan` response:

```json
{
  "scan_id": "a1b2",
  "elapsed_ms": 640,
  "titles": [
    {
      "imdb_id": "tt0903747",
      "title": "Breaking Bad",
      "year": 2008,
      "type": "tvSeries",
      "ocr_text": "BREAKING BAD",
      "confidence": 0.94,
      "box": {"x": 0.12, "y": 0.41, "w": 0.18, "h": 0.06},
      "ratings": {"imdb": 9.5, "imdb_votes": 2300000, "rt_critic": 96, "metacritic": 87}
    }
  ]
}
```

Boxes are fractions of the frame (0–1), so the frontend can draw them at any screen size. A missing score is `null`.

### Database schema

| Table | Columns | Purpose |
| --- | --- | --- |
| `titles` | `imdb_id` PK, `title`, `norm_title`, `year`, `type`, `runtime`, `genres` | Filtered IMDb titles |
| `ratings` | `imdb_id` PK, `rating`, `votes` | IMDb scores, rebuilt daily |
| `aliases` | `imdb_id`, `norm_title` | US/English alternate titles from `title.akas` |
| `titles_fts` | FTS5 over `norm_title` (titles + aliases) | Fast candidate search |
| `omdb_cache` | `imdb_id` PK, `rt_critic`, `metacritic`, `plot`, `fetched_at` | Cached OMDb results |
| `match_cache` | `norm_text` PK, `imdb_id`, `confidence` | OCR text already resolved |

### Scan pipeline

1. Decode the JPEG; downscale so the long edge is at most 1280 px.
2. Run OCR; get text lines with boxes and confidence.
3. Filter: drop confidence < 0.6, fewer than 2 letters, and streaming UI words ("Continue Watching", "Top 10", "Trending Now", "Play", "Episodes", "New Season", service names).
4. Merge lines that sit stacked inside one poster (title art often wraps onto two lines).
5. Normalise: lowercase, strip punctuation, "&" to "and", collapse spaces.
6. Match each text:
   1. `match_cache` hit → done.
   2. FTS5 query → top 20 candidates.
   3. Score with `rapidfuzz` token-sort ratio, plus a small boost for log(votes) so popular titles win ties.
   4. Accept if score ≥ 88, or ≥ 80 with an 8-point lead over the runner-up.
   5. Otherwise ask TMDb search; accept its top hit only if it maps to an IMDb ID and scores ≥ 80.
7. Attach the local IMDb score; attach RT from `omdb_cache`, or fetch from OMDb with a 1.5 s timeout (return `null` and fill it on the next scan if slow).
8. Return titles sorted top-left to bottom-right.

**Latency budget per scan:** upload 150 ms, OCR 300–600 ms, matching < 50 ms, cached ratings < 10 ms. Target under 1 s end to end.

## Frontend spec

A single static page in plain HTML, CSS and JavaScript (no framework) captures frames, calls `/scan`, and draws either the list or the badges over the video.

### Camera and frame loop

- `getUserMedia({video: {facingMode: "environment", width: 1920}})` into a full-screen `<video>`; requires HTTPS.
- Every scan: draw the current frame to an offscreen `<canvas>`, downscale to 1280 px long edge, `toBlob("image/jpeg", 0.7)` (about 100–200 KB).
- Only one scan in flight at a time: send the next frame when the previous response returns, with a 700 ms minimum gap. This self-paces to the server's speed.
- Skip a scan when the frame barely changed (compare a 32×18 grayscale thumbnail against the last one sent).
- Pause button stops the loop and freezes the video frame.

### Client state

- `seen`: map of `imdb_id` → `{title, ratings, firstSeen, lastSeen}`; drives List mode.
- `current`: titles in the latest scan with their boxes; drives AR mode and list highlighting.
- Kept in memory; optionally saved to `localStorage` so the list survives a reload.

### Rendering

- **List mode:** a DOM panel over the video, rebuilt from `seen` sorted by `firstSeen`, last 8 shown. CSS transitions for rows sliding up and fading.
- **AR mode:** a `<canvas>` the same size as the video. Each box (0–1 fractions) is mapped to screen pixels, accounting for `object-fit: cover` cropping; a rounded badge is drawn just above the title.
- **Smoothing:** badges ease toward new positions over 150 ms instead of jumping; a badge missing from 2 scans in a row fades out.
- **Motion compensation:** read `deviceorientation` (iOS needs a permission tap); between scans, shift all badges by the change in phone yaw and pitch times a pixels-per-degree factor tuned on a real TV.

### Packaging

- Served by the FastAPI app as static files, so one deploy and no CORS.
- A web manifest and icon so "Add to Home Screen" opens it full screen like an app.

## Build plan

Build the backend first, because it can be tested with photos before any camera code exists; the first version you can point at your TV is Phase 3.

&#91;embedded content: build roadmap · 7 phases, each with a gate\]

Don't start a phase until the previous gate passes. Phases 1–2 are pure Python, the part you can read and debug most easily.

### Phase checklist

**Phase 0 · Setup**

- [ ] Create the repo with `backend/` and `frontend/` folders
- [ ] Get free OMDb and TMDb API keys; store them in `.env`
- [ ] FastAPI app with `/health`, run with Uvicorn

**Phase 1 · Title database**

- [ ] `build_imdb_db.py`: download `title.basics`, `title.ratings`, `title.akas`; filter types and votes; write SQLite + FTS5
- [ ] `matcher.py`: normalise text, FTS5 candidates, rapidfuzz scoring, thresholds
- [ ] `ratings.py`: local IMDb score, OMDb client with 7-day cache
- [ ] `/lookup` endpoint and a test list of 20 titles, including tricky ones ("Us", "You", sequels)

**Phase 2 · OCR and /scan**

- [ ] Photograph 15+ screens across Netflix, Prime, Disney+, Max; write expected titles per photo
- [ ] `ocr.py`: RapidOCR, confidence filter, UI-word stoplist, line merging
- [ ] `/scan` endpoint returning titles, boxes and ratings
- [ ] Fixture test that prints accuracy and timing per photo

**Phase 3 · List mode frontend**

- [ ] Camera page, frame loop with one request in flight, change detection
- [ ] List panel: append, dedupe, cap 8, highlight current, colour scores, tap to expand
- [ ] Test on the phone through an HTTPS tunnel (ngrok or Cloudflare Tunnel)

**Phase 4 · Deploy**

- [ ] Dockerfile; deploy to Render or Fly.io; nightly job rebuilds the IMDb data
- [ ] Web manifest and icon; send the link to friends

**Phase 5 · AR-style mode**

- [ ] Badge canvas with `object-fit: cover` mapping and easing
- [ ] Motion-sensor nudging with the iOS permission prompt; mode toggle

**Phase 6 · Tune and decide**

- [ ] Log misreads from real use and fix the top causes
- [ ] Decide on a vision AI fallback and on native v2

## Risks, open questions and v2

The biggest risk is OCR misreading stylised title art; it has a clear fallback, so it should not block v1.

| Risk | Likelihood | Mitigation |
| --- | --- | --- |
| OCR misreads logo-style titles | High | Fixture tests from real TV photos; swap in a vision AI model for frames with no confident match |
| Wrong match for short or generic titles ("Us", "Lost") | Medium | Votes boost, year from expanded view when visible, hide low-confidence matches |
| Badge lag feels broken in AR mode | Medium | Ship List mode first; smoothing + motion compensation; native v2 if still bad |
| Free host too slow for OCR (cold starts, small CPU) | Medium | Measure in Phase 4; fall back to Fly.io with more RAM or a cheap VPS |
| OMDb key throttled or RT data missing | Low | Aggressive caching; show IMDb alone; scraper as backup |
| Glare and moiré from photographing a TV | Medium | Tell users to hold steady and avoid reflections; slight angle helps |

### Open questions

- Free OCR or a vision AI model as the default? Decide after Phase 2 fixture results.
- Show RT audience score too, which only scrapers provide?
- Which free host: Render (sleeps when idle) or Fly.io (more setup)?

### v2 ideas

- Native Swift app with ARKit + on-device Vision, reusing the backend.
- "Where to watch" from TMDb's watch-provider data.
- Personal filters: dim anything under a chosen IMDb score.
- Watchlist and simple recommendations from titles you lingered on.
