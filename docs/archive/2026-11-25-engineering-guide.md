# Kibitz — Engineering Guide

Nov 25, 2026 · @Ivan Arevalo

This guide covers how the app is built: the stack, data flow, storage, API contract, tooling and the practices the code follows. It complements the [Product & Technical Spec](https://claude.ai/artifact/4JRbDqd8crMGdd1TY4rK1z), which covers what we build and in what order. Where the two overlap, the spec decides the product and this guide decides the code.

## Tech stack

Python does all the real work on the server; the phone runs a small framework-free JavaScript page. Every choice below favours fewer moving parts.

| Part | Choice | Why |
| --- | --- | --- |
| Backend language | Python 3.12 | The language you know; the best OCR and fuzzy-matching libraries are Python |
| Web framework | FastAPI + Uvicorn | Async I/O for OMDb/TMDb calls; Pydantic models validate every request and response and generate OpenAPI docs for free |
| Models and settings | Pydantic v2 + pydantic-settings | One place for API shapes and typed config read from env vars |
| OCR | RapidOCR (ONNX Runtime, CPU) | No GPU needed, fast on small servers; hidden behind an interface so EasyOCR or a vision model can be swapped in |
| Fuzzy matching | rapidfuzz | C++-backed and much faster than older libraries like fuzzywuzzy |
| Database | SQLite with FTS5 | Read-mostly data, one file, no database server; ships inside the container |
| HTTP client | httpx (async) | Timeouts and retries built in; easy to fake in tests with respx |
| Frontend | HTML, CSS, vanilla JavaScript ES modules | The UI is one screen; no framework and no build step means less to break and less to learn |
| Frontend types | JSDoc annotations checked by `tsc --noEmit` | Type safety without converting to TypeScript or adding a bundler |
| Python env + packages | uv | One fast tool for Python versions, virtualenvs, dependencies and the lockfile |
| Container | Docker, `python:3.12-slim` | The same image runs locally, in CI and on the host |
| Hosting | Fly.io or Render (free tier) | HTTPS included, deploy from GitHub |
| CI | GitHub Actions | Free for this size, lives next to the code |

**Deliberately not used in v1:** React or another frontend framework (one screen does not need it), Postgres (no concurrent writes worth a server), Redis (SQLite already caches), Celery or queues (no background jobs beyond one nightly rebuild).

## System architecture

One Docker container on one small host runs everything: it serves the static page and the API, and keeps both SQLite files on a mounted volume. Inside it, the code is layered so `domain/` never depends on I/O.

&#91;embedded content: deployment and layers · phone, host, external services, GitHub\]

The phone talks only to the container. Only `adapters/` reaches the outside world (OMDb and TMDb at request time), while the nightly job downloads the IMDb files into the volume. GitHub Actions is the only path to production.

| Boundary | Crosses it | Protects |
| --- | --- | --- |
| Phone ↔ container | HTTPS + `X-Access-Code` | OMDb quota, server CPU |
| `services/` ↔ `adapters/` | Protocols in `ports.py` | Swapping OCR engines or data sources without touching logic |
| Container ↔ volume | `DATA_DIR` | Cache survives deploys; rebuilds never touch the cache |
| GitHub ↔ host | `FLY_API_TOKEN` in Actions secrets | Nothing deploys without passing CI |

## Data flow

A scan is one synchronous request that returns in about a second. OCR is the slow, CPU-bound step, so it runs in a worker thread; every lookup after it is cache-first.

&#91;embedded content: scan request sequence · one POST /scan\]

Dashed arrows are return values. The TMDb call happens only when local matching is unsure, and OMDb only when `omdb_cache` misses, so a repeat scan of the same screen touches neither external service.

**Other flows**

- **Expand a row:** the page calls `GET /api/v1/titles/{imdb_id}`; served from `imdb.db` + `omdb_cache` with no OCR.
- **Nightly rebuild:** GitHub Actions → `fly ssh` → `build_imdb_db.py` downloads the datasets, builds `imdb.db.new`, checks it and swaps it in (see Data and storage). The running app keeps serving throughout.
- **Client state:** the page keeps `seen` and `current` in memory (optionally `localStorage`); nothing about what a user scanned is stored on the server except anonymous cache rows keyed by title text.

## Data and storage

Storage is two SQLite files with different lifecycles: `imdb.db` is a read-only build artifact replaced nightly, and `cache.db` holds everything the app learns at runtime and is never thrown away.

| File | Contents | Written by | Lifecycle |
| --- | --- | --- | --- |
| `imdb.db` | Titles, ratings, aliases, FTS index, build metadata | `scripts/build_imdb_db.py` only | Rebuilt nightly, swapped atomically, opened read-only |
| `cache.db` | OMDb results, OCR-text matches | The running app | Persistent volume; survives rebuilds and deploys |

Splitting them keeps the rebuild simple (build a new file, swap it in) and means a bad rebuild can never wipe the cache.

### Schema: `imdb.db`

```sql
CREATE TABLE titles (
  imdb_id    TEXT PRIMARY KEY,           -- 'tt0903747'
  title      TEXT NOT NULL,
  norm_title TEXT NOT NULL,
  year       INTEGER,
  end_year   INTEGER,
  type       TEXT NOT NULL CHECK (type IN ('movie','tvSeries','tvMiniSeries','tvMovie')),
  runtime    INTEGER,
  genres     TEXT                        -- comma-separated
);
CREATE TABLE ratings (
  imdb_id TEXT PRIMARY KEY REFERENCES titles(imdb_id),
  rating  REAL NOT NULL,
  votes   INTEGER NOT NULL
);
CREATE TABLE aliases (
  imdb_id    TEXT NOT NULL REFERENCES titles(imdb_id),
  norm_title TEXT NOT NULL,
  PRIMARY KEY (imdb_id, norm_title)
);
CREATE VIRTUAL TABLE titles_fts USING fts5(
  norm_title, imdb_id UNINDEXED,
  tokenize = 'unicode61 remove_diacritics 2'
);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);  -- built_at, source_date, schema_version, row counts
```

### Schema: `cache.db`

```sql
CREATE TABLE omdb_cache (
  imdb_id      TEXT PRIMARY KEY,
  rt_critic    INTEGER,                  -- NULL when RT has no score
  metacritic   INTEGER,
  plot         TEXT,
  payload_json TEXT NOT NULL,            -- raw response, for fields we add later
  fetched_at   TEXT NOT NULL             -- ISO 8601 UTC
);
CREATE TABLE match_cache (
  norm_text  TEXT PRIMARY KEY,
  imdb_id    TEXT,                       -- NULL = known non-match
  confidence REAL NOT NULL,
  created_at TEXT NOT NULL
);
```

### Nightly build job

1. Download `title.basics`, `title.ratings` and `title.akas` (`.tsv.gz`) from datasets.imdbws.com.
2. Stream-parse with the standard `csv` module (no pandas, to keep memory low on a small host).
3. Keep titles of the four types above with at least 500 votes; keep US or English aliases only.
4. Insert in batches inside one transaction into `imdb.db.new`; build the FTS index; `VACUUM`.
5. Sanity checks: row count above a floor (for example 100,000) and a handful of known titles present. Fail loudly otherwise.
6. `os.replace("imdb.db.new", "imdb.db")`, an atomic swap; the app reopens on its next request.

### Rules

- `imdb.db` is opened with `?mode=ro`; nothing at runtime writes to it.
- `cache.db` runs in WAL mode so reads never block on a cache write.
- No migration framework: `imdb.db` is rebuilt from scratch, and `cache.db` uses numbered SQL files in `migrations/` applied at startup and tracked with `PRAGMA user_version`.
- Cache expiry: OMDb rows after 7 days; non-matches (`imdb_id` NULL) after 1 day; all `match_cache` rows when `schema_version` changes.
- All timestamps are UTC ISO 8601 strings.

## API contract

All endpoints live under `/api/v1`, take and return JSON (except the image upload), and are defined by Pydantic models, so FastAPI's generated OpenAPI page at `/docs` is the living contract.

| Method | Path | Request | Success | Errors |
| --- | --- | --- | --- | --- |
| GET | `/api/v1/health` | – | `200 Health` | `503` if `imdb.db` missing |
| POST | `/api/v1/scan` | `multipart/form-data`, field `image` (JPEG, ≤ 2 MB, long edge ≤ 1280 px) | `200 ScanResponse` | `400` bad image, `413` too large, `429` rate limit |
| GET | `/api/v1/lookup` | `?title=&year=` | `200 TitleMatch` | `404` no confident match |
| GET | `/api/v1/titles/{imdb_id}` | – | `200 TitleDetail` | `404` unknown ID |

### Models

```python
class Ratings(BaseModel):
    imdb: float | None
    imdb_votes: int | None
    rt_critic: int | None          # 0-100
    metacritic: int | None         # 0-100

class Box(BaseModel):              # fractions of the frame, 0-1
    x: float
    y: float
    w: float
    h: float

class TitleMatch(BaseModel):
    imdb_id: str                   # 'tt\d+'
    title: str
    year: int | None
    type: Literal["movie", "tvSeries", "tvMiniSeries", "tvMovie"]
    confidence: float              # 0-1
    ratings: Ratings

class ScanTitle(TitleMatch):
    ocr_text: str
    box: Box

class ScanResponse(BaseModel):
    scan_id: str
    elapsed_ms: int
    titles: list[ScanTitle]        # sorted top-left to bottom-right

class TitleDetail(TitleMatch):
    runtime: int | None
    genres: list[str]
    plot: str | None
    imdb_url: str
    rt_url: str | None

class Health(BaseModel):
    status: Literal["ok", "degraded"]
    imdb_rows: int
    imdb_built_at: datetime
    cache_rows: int
```

### Rules

- **Errors** share one shape: `{"error": {"code": "image_too_large", "message": "..."}}`. Codes are stable snake\_case strings the frontend can switch on.
- **Partial data is not an error.** If OMDb is slow or down, `/scan` still returns `200` with `rt_critic: null`; `/health` reports `degraded`.
- **Access code.** Every `/api` request carries `X-Access-Code`, a shared secret you give friends, so strangers can't burn the OMDb quota. Wrong or missing → `401`.
- **Rate limit.** In-memory, per IP: 3 scans per second, 2,000 per day.
- **Versioning.** Additive changes (new optional fields) stay in `v1`; renaming or removing a field means `v2`. The frontend ships with the backend, so `v2` is only needed if a native app ever depends on the API.
- **CORS** is off: the frontend is served from the same origin.

## Repository layout and module boundaries

One repo holds backend, frontend and docs. The backend is split into layers so the matching logic is plain Python you can test without a server, a database or the internet.

```
kibitz/
├── backend/
│   ├── pyproject.toml  uv.lock  .python-version
│   ├── src/kibitz/
│   │   ├── main.py              # app factory: builds adapters, wires services
│   │   ├── config.py            # Settings via pydantic-settings
│   │   ├── api/
│   │   │   ├── routes.py        # thin HTTP handlers
│   │   │   ├── schemas.py       # Pydantic request/response models
│   │   │   └── deps.py          # access code, rate limit, service injection
│   │   ├── services/
│   │   │   └── scan_service.py  # OCR → filter → match → ratings
│   │   ├── domain/              # pure logic, no I/O
│   │   │   ├── models.py        # dataclasses: OcrLine, Candidate, Match
│   │   │   ├── normalize.py
│   │   │   ├── text_filter.py   # stoplist, line merging
│   │   │   └── matching.py      # scoring and thresholds
│   │   ├── ports.py             # Protocols: OcrEngine, TitleIndex, RatingsSource, MatchCache
│   │   └── adapters/
│   │       ├── ocr_rapid.py
│   │       ├── sqlite_index.py
│   │       ├── sqlite_cache.py
│   │       ├── omdb.py
│   │       └── tmdb.py
│   ├── migrations/              # numbered SQL for cache.db
│   ├── scripts/build_imdb_db.py
│   └── tests/  unit/  integration/  eval/  fixtures/
├── frontend/
│   ├── index.html  styles.css  manifest.webmanifest
│   ├── js/
│   │   ├── main.js              # wiring only
│   │   ├── camera.js            # getUserMedia, frame capture, change detection
│   │   ├── api.js               # fetch wrapper, error codes
│   │   ├── state.js             # seen/current titles, pure functions
│   │   ├── geometry.js          # box → screen mapping, pure
│   │   ├── motion.js            # deviceorientation offsets
│   │   ├── list-view.js
│   │   └── ar-view.js
│   ├── tests/
│   └── package.json  biome.json  jsconfig.json   # dev tools only
├── docs/
├── .github/workflows/
├── .pre-commit-config.yaml
├── Dockerfile  fly.toml
├── justfile
├── CLAUDE.md
└── README.md
```

### Dependency rules

- `api` → `services` → `domain` and `ports`. Arrows point inward only.
- `domain` imports nothing from FastAPI, httpx, sqlite3 or onnxruntime. It is the easiest code to test and the code most likely to change while tuning accuracy.
- `adapters` implement the Protocols in `ports.py`; only `main.py` knows which adapter is used.
- Route handlers parse input, call one service method and map the result to a schema. No logic lives in them.
- Frontend: `state.js` and `geometry.js` are pure (no DOM, no network) so they can be unit-tested; only the `*-view.js` files touch the DOM.

These rules are enforced by import-linter in CI (see Code quality tooling).

## Development environment

uv manages Python, `just` gives every common task one short command, and a Cloudflare tunnel gets the local server onto your phone over HTTPS.

| Tool | Purpose | Pinned in |
| --- | --- | --- |
| [uv](https://docs.astral.sh/uv/) | Installs Python 3.12, creates the venv, resolves and locks dependencies, runs commands | `.python-version`, `pyproject.toml`, `uv.lock` |
| Node.js LTS + npm | Dev tools only (Biome, tsc, Vitest, Playwright); never used at runtime | `.nvmrc`, `package-lock.json` |
| [just](https://github.com/casey/just) | Task runner; one place to find every command | `justfile` |
| Docker | Runs the production image locally to catch "works on my machine" bugs | `Dockerfile` |
| cloudflared (or ngrok) | Public HTTPS URL for testing the camera on your iPhone | – |
| pre-commit | Runs linters before each commit | `.pre-commit-config.yaml` |

### First-time setup

1. Install uv, just, Node LTS and Docker.
2. `just setup` — runs `uv sync`, `npm ci` in `frontend/`, and `pre-commit install`.
3. Copy `.env.example` to `.env` and fill in `OMDB_API_KEY`, `TMDB_API_KEY` and `ACCESS_CODE`.
4. `just build-db` — downloads the IMDb datasets and builds `data/imdb.db` (a few minutes, first time only).
5. `just dev` — starts Uvicorn with reload on `http://localhost:8000`.
6. `just tunnel` — prints an HTTPS URL; open it on your phone.

### `justfile` recipes

| Command | Runs |
| --- | --- |
| `just dev` | `uv run uvicorn kibitz.main:app --reload` |
| `just test` | Backend unit + integration tests, then frontend unit tests |
| `just eval` | OCR accuracy eval over the fixture photos, prints the score table |
| `just lint` | Ruff check + format check, Pyright, import-linter, Biome, tsc |
| `just fix` | Ruff and Biome with autofix |
| `just build-db` | `uv run python scripts/build_imdb_db.py` |
| `just docker` | Build and run the production image locally |
| `just tunnel` | `cloudflared tunnel --url http://localhost:8000` |
| `just ci` | Everything CI runs, in the same order |

### Configuration

All settings come from environment variables, read once by a `Settings` class in `config.py`. `.env` is gitignored; `.env.example` lists every variable with a dummy value and a comment.

| Variable | Example | Notes |
| --- | --- | --- |
| `OMDB_API_KEY` | `abc123` | Required |
| `TMDB_API_KEY` | `eyJ...` | Required for fallback matching |
| `ACCESS_CODE` | `popcorn-42` | Shared with friends |
| `DATA_DIR` | `./data` | Holds `imdb.db` and `cache.db`; a mounted volume in production |
| `OCR_ENGINE` | `rapid` | `rapid`, `easy` or `vision` |
| `LOG_LEVEL` | `INFO` |  |
| `ENV` | `dev` | `dev`, `test` or `prod`; `prod` turns off `/docs` |

## Code quality tooling

Each language gets one formatter and one linter. Fast checks run on every commit through pre-commit, and the slower type checks run before push and in CI.

| Tool | Language | Checks | When |
| --- | --- | --- | --- |
| Ruff (lint) | Python | Errors, import order, bug patterns, modern syntax, security smells | Commit, CI |
| Ruff (format) | Python | Black-compatible formatting | Commit, CI |
| Pyright | Python | Types; `strict` for `domain/` and `services/`, `standard` elsewhere | Push, CI |
| import-linter | Python | Layer rules from Repository layout | CI |
| Biome | JS, CSS, JSON | Lint + format in one tool | Commit, CI |
| `tsc --noEmit` | JS | JSDoc types with `checkJs` | Push, CI |
| gitleaks | All | Committed secrets | Commit, CI |

### Ruff configuration (`pyproject.toml`)

```toml
[tool.ruff]
target-version = "py312"
line-length = 100

[tool.ruff.lint]
select = [
  "E", "F", "W",   # pycodestyle, pyflakes
  "I",             # import sorting
  "B",             # bugbear: likely bugs
  "UP",            # pyupgrade: modern syntax
  "SIM",           # simplifications
  "N",             # naming
  "ASYNC",         # blocking calls inside async code
  "S",             # bandit security checks
  "PTH",           # pathlib over os.path
  "RUF",           # ruff-specific
]

[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S101"]   # asserts are fine in tests
```

### pre-commit hooks (`.pre-commit-config.yaml`)

- `ruff` (with `--fix`) and `ruff-format`
- `biome check --write` on `frontend/`
- `trailing-whitespace`, `end-of-file-fixer`, `check-yaml`, `check-toml`, `check-merge-conflict`
- `check-added-large-files` with a 1 MB limit, so a TV photo outside `tests/fixtures/` can't sneak in
- `detect-private-key` and `gitleaks`
- `uv-lock` check, so `pyproject.toml` and `uv.lock` never drift
- Pre-push stage: `pyright` and `tsc --noEmit`

### Editor

VS Code with the Ruff, Pylance (Pyright) and Biome extensions, format on save. Settings live in `.vscode/settings.json` so they match CI exactly.

## Testing strategy

Most tests target the pure matching logic, where bugs are cheap to find. A separate accuracy eval on real TV photos is the number that tells you whether the app actually works.

| Layer | What it covers | Tools | Runs |
| --- | --- | --- | --- |
| Unit (backend) | `normalize`, `text_filter`, `matching` thresholds, rate limiter, settings | pytest, Hypothesis | Every commit (CI), seconds |
| Unit (frontend) | `state.js` (dedupe, cap 8, highlight), `geometry.js` (box → screen with `object-fit: cover`) | Vitest | Every commit (CI) |
| Integration | Routes through FastAPI's `TestClient` with fake OCR; SQLite adapters against a fixture `imdb.db` built from about 200 sample titles; OMDb/TMDb mocked with respx | pytest, respx | Every commit (CI) |
| Contract | Snapshot of the OpenAPI schema, so any API change shows up in review | pytest + syrupy | Every commit (CI) |
| Build script | Sample TSVs → database → row counts, FTS works, sanity checks fail on bad input | pytest | Every commit (CI) |
| Accuracy eval | Real OCR on 15+ labelled TV photos: recall, precision, latency | `just eval` | Locally on OCR/matching changes; CI on main |
| End-to-end smoke | Chromium with a fake camera fed from a recorded clip; asserts the list fills | Playwright | CI on main |
| Manual | Real phone, real TV, 3 streaming services, both modes | Checklist in `docs/runbooks/` | Before sharing a release |

### Accuracy eval

- Each photo in `tests/fixtures/screens/` has a sidecar file listing the IMDb IDs a person can read on it.
- Metrics: **recall** (expected titles found), **precision** (shown titles that are correct), p50/p95 latency.
- `eval/baseline.json` stores the last accepted scores. CI fails if recall or precision drops more than 3 points. An intentional change updates the baseline in the same PR.
- Wrong matches matter more than missed ones. Showing a 9.1 on the wrong movie is worse than showing nothing, so tune for precision first.

### Rules

- Unit and integration tests never touch the network; `pytest-socket` makes an accidental call fail the test.
- Fakes over mocks: `FakeOcrEngine` and `InMemoryCache` implement the same Protocols as the real adapters, so tests read like real usage.
- Property tests where invariants exist: `normalize(normalize(x)) == normalize(x)`; mapped boxes always land inside the screen.
- Every bug fixed from real use gets a regression test or a new fixture photo first.
- Coverage: aim for 90% on `domain/` and `services/`; no global target, and a number is never a reason to write a pointless test.

## CI/CD

Four GitHub Actions workflows: fast checks on every pull request, a fuller run plus deploy on `main`, a nightly data rebuild, and Dependabot for updates. `main` is always deployable.

| Workflow | Trigger | Jobs | Target time |
| --- | --- | --- | --- |
| `ci.yml` | Pull request, push to any branch | **backend**: `uv sync --frozen`, Ruff check + format check, Pyright, import-linter, pytest with coverage · **frontend**: `npm ci`, `biome ci`, `tsc --noEmit`, Vitest · **image**: `docker build` (no push) | Under 5 min, jobs in parallel |
| `main.yml` | Push to `main` | Everything in `ci.yml` → accuracy eval vs baseline → Playwright smoke → deploy → `curl /api/v1/health` on the live URL | Under 15 min |
| `nightly-data.yml` | Cron, 10:00 UTC daily (2 am Pacific) | Runs `build_imdb_db.py` on the host (`fly ssh console -C ...`), then checks `/health` reports the new `imdb_built_at` | – |
| `dependabot.yml` | Weekly | Update PRs for uv, npm, GitHub Actions and the Docker base image | – |

### Pipeline details

- `astral-sh/setup-uv` with caching keyed on `uv.lock`; `actions/setup-node` with npm caching.
- `--frozen` everywhere: CI never resolves new versions, so it tests exactly what is locked.
- The eval and Playwright jobs run only on `main` because they are slower and need the OCR model.
- Secrets (`FLY_API_TOKEN`, `OMDB_API_KEY` for the eval) live in GitHub Actions secrets, never in the repo.

### Docker image

- Multi-stage build: stage 1 runs `uv sync --frozen --no-dev` into a venv; stage 2 copies the venv, `src/` and `frontend/` onto `python:3.12-slim`.
- Runs as a non-root user; `HEALTHCHECK` hits `/api/v1/health`.
- The OCR model files are downloaded at build time so cold starts don't fetch them.
- `data/` is a mounted volume, not part of the image.

### Branching and releases

- Short-lived branches off `main`; pull request even when working solo, so CI and Claude's review run.
- Branch protection on `main`: `ci.yml` must pass; squash merge only.
- Every deploy is tagged with the short commit SHA. Rollback means redeploying the previous release (`fly releases` then `fly deploy --image ...`).

## Engineering principles

The guiding shape is a pure core with thin I/O at the edges ("functional core, imperative shell"). SOLID, DRY, KISS and YAGNI apply where they protect that shape, and stop where they would add ceremony to a small app.

### SOLID, applied

| Principle | What it means here | Concrete example |
| --- | --- | --- |
| Single responsibility | Each module has one reason to change | `text_filter.py` changes when streaming UIs change; `matching.py` when accuracy tuning changes; neither touches HTTP |
| Open/closed | Add behaviour by adding code, not editing working code | A new OCR engine is a new file in `adapters/` that implements `OcrEngine`; `scan_service.py` doesn't change |
| Liskov substitution | Every implementation of a Protocol honours the same contract | All `OcrEngine`s return boxes as 0–1 fractions with the origin top-left, including the test fake |
| Interface segregation | Small Protocols, each with one or two methods | `TitleIndex.search()`, `RatingsSource.get()`, `MatchCache.get()/put()` rather than one big repository |
| Dependency inversion | Services depend on Protocols; only `main.py` picks the concrete class | Tests pass `FakeOcrEngine`; production passes `RapidOcrEngine`, with no `if testing:` anywhere |

### DRY, KISS and YAGNI

- **DRY where drift causes bugs.** The same `normalize()` runs in the build script and at scan time; if they ever differ, matching silently breaks. Thresholds and the UI stoplist live in one config module. Pydantic models are the single source for the API docs.
- **But not across the language boundary.** Small duplication between Python schemas and JSDoc types is fine; generating clients is not worth it for four endpoints.
- **KISS.** SQLite over Postgres, vanilla JS over a framework, an in-process rate limiter over Redis. Choose the boring option until a measurement says otherwise.
- **YAGNI.** No accounts, queues, plugin system or feature flags in v1. The Protocol boundaries already leave room for v2.

### Principles specific to this app

- **Precision over recall.** A wrong rating on the wrong movie destroys trust; a missing one is shrugged off. When in doubt, don't show it.
- **Fail soft on enrichment, fail loud on invariants.** A missing RT score returns `null` and the scan succeeds. A data build with too few rows aborts before swapping.
- **Idempotent jobs.** The build script and the cache writes (upserts) are safe to rerun at any time.
- **Measure before optimising.** Every scan logs time per stage (decode, OCR, match, ratings); optimise the slowest stage, not the one that seems slow.
- **Privacy by default.** Camera frames live in memory for one request and are never written to disk or logs. Saving a frame as a new fixture is a deliberate dev-only action.
- **Untrusted input.** Uploads are size- and type-checked before decoding; OCR text only reaches SQL through parameters and escaped FTS queries.
- **Explicit over implicit.** Typed settings, typed models, no hidden globals; the app factory builds and wires everything in one place.

### Patterns in use

| Pattern | Where |
| --- | --- |
| Ports and adapters (hexagonal) | `ports.py` + `adapters/` |
| Strategy | Choosing the OCR engine by `OCR_ENGINE` |
| Cache-aside | OMDb lookups and OCR-text matches |
| Pipeline | `scan_service` as small functions: decode → OCR → filter → match → enrich |
| App factory + dependency injection | `create_app(settings)` in `main.py`; FastAPI `Depends` for services |
| Atomic swap | `imdb.db.new` → `imdb.db` with `os.replace` |

Prefer composition over inheritance; the only inheritance is the Pydantic models in the API contract.

## Conventions

These rules cover what the tools can't enforce. They also go into `CLAUDE.md`, so Claude follows them too.

### Python

- Type hints on every function signature; `dataclass(frozen=True, slots=True)` for domain objects, Pydantic only at the API edge and for settings.
- Names: `snake_case` functions and modules, `PascalCase` classes, `UPPER_SNAKE` constants. Protocols are nouns (`OcrEngine`), adapters say what they wrap (`RapidOcrEngine`).
- Short docstrings (one line, plus Args/Returns only when not obvious) on public functions.
- **Never block the event loop.** OCR and image decoding are CPU-bound, so run them with `anyio.to_thread.run_sync`; all network calls use async httpx.
- `pathlib` for paths, f-strings for formatting, no wildcard imports, no mutable default arguments.

### JavaScript

- ES modules, `const` by default, no globals; `// @ts-check` with JSDoc types at the top of each file.
- DOM access only in `*-view.js` and `main.js`; everything else is pure functions.
- One `requestAnimationFrame` loop for drawing; no `setInterval` for rendering.

### Errors

- Domain code raises specific exceptions (`ImageTooLarge`, `NoConfidentMatch`). One FastAPI exception handler maps them to the error shape and status codes in the API contract.
- No bare `except:`. Catch the narrowest exception and either handle it or add context and re-raise.
- Every outbound call has a timeout (OMDb 1.5 s, TMDb 3 s) and at most one retry with backoff. A failure degrades the response, it doesn't fail it.

### Logging

- Standard `logging`, JSON lines in production, readable text in dev.
- One summary line per scan: `scan_id`, time per stage, titles found, cache hits, engine.
- Never log images, the access code, API keys or full OMDb payloads.
- Levels: `DEBUG` per-candidate scores (dev only), `INFO` per request, `WARNING` degraded upstream, `ERROR` unexpected exceptions with stack traces.

### Config, secrets and dependencies

- Secrets only in `.env` locally and in Fly/Render secrets in production; `.env.example` is kept in sync with `Settings`.
- A leaked key is rotated immediately, not just deleted from git history.
- New dependencies need a reason in the PR description; prefer the standard library. `uv add` and `npm i -D` only, so the lockfiles stay correct.

### Git

- [Conventional Commits](https://www.conventionalcommits.org/): `feat:`, `fix:`, `test:`, `refactor:`, `docs:`, `chore:`, `perf:`. Small commits that each pass tests.
- Branch names: `feat/list-mode`, `fix/ocr-roman-numerals`.
- PR template checklist: tests added, `just ci` passes, eval not regressed (if OCR or matching changed), docs updated (if a contract or architecture changed).

## Building with Claude Code

The same setup as Nem and the Cooking Agent, adapted to this app: `CLAUDE.md` carries the rules, hooks run checks automatically, subagents review with fresh eyes, and every task starts with `/plan` and ends with `/review`.

### `CLAUDE.md`

- **Map.** A two-paragraph architecture summary, the layer rules, and links into `docs/`.
- **Environment.** uv only (never pip); `just dev`, `just test`, `just eval`, `just lint`, `just ci`.
- **Conventions.** A summary of the Conventions section above; `domain/` stays pure; every OCR engine returns 0–1 boxes.
- **Accuracy rule.** Any change to `normalize`, `text_filter` or `matching` must run `just eval` and report the delta; precision may not drop.
- **Testing.** No network in tests; fakes over mocks; done means `just ci` passes.
- **Ask first.** Before adding a dependency, changing the API contract, changing the database schema, or touching the access-code or rate-limit code.
- **Secrets.** Claude maintains `.env.example`; you fill `.env`.
- **Commits.** Conventional, small; docs updated in the same commit as any contract or architecture change.

### Hooks (`.claude/settings.json`)

| Event | Matcher | Does |
| --- | --- | --- |
| `PreToolUse` | Read, Edit, Write | Block access to `.env*` except `.env.example` |
| `PreToolUse` | Bash | Block `pip install`, `poetry` and `rm -rf data/` |
| `PostToolUse` | Edit, Write on `**/*.py` | Ruff format + fix on the file, then that module's unit tests |
| `PostToolUse` | Edit, Write on `frontend/js/**` | Biome on the file, then related Vitest tests |
| `PostToolUse` | Edit, Write on `domain/**` | Run the eval on a 5-photo sample and print the recall/precision delta |
| `Stop` | – | Warn if `api/schemas.py` changed but the OpenAPI snapshot or `docs/contracts/api.md` didn't |
| `SessionStart` | – | Print the current phase from `docs/roadmap.md` and the last eval scores |

### Subagents (`.claude/agents/`)

| Subagent | Job | Tools |
| --- | --- | --- |
| `code-reviewer` | Fresh-context review of a diff against `CLAUDE.md` and this guide | Read-only |
| `accuracy-analyst` | Reads eval failures and groups them by cause (OCR misread, filtered out, wrong match, no candidate) before anyone tunes thresholds | Read + run eval |
| `security-reviewer` | Upload handling, SQL/FTS escaping, secrets, access code, rate limit | Read-only |
| `doc-updater` | Turns notes in `docs/inbox/` into decision records and page edits | Edit `docs/` only |

### Skills (`.claude/skills/`)

| Skill | Invoked by | Does |
| --- | --- | --- |
| `/plan` | You | Writes a short plan for the task into `docs/plans/` before any code |
| `/review` | You | Runs the code and security reviewers on the current branch |
| `/eval` | You or Claude | Runs the full accuracy eval and compares it with the baseline |
| `/add-fixture` | You | Turns a TV photo into a labelled fixture: strips EXIF, asks for the visible IMDb IDs, writes the sidecar |
| `/new-adapter` | You or Claude | Scaffolds a Protocol implementation, its fake and a contract test |
| `/update-docs` | You | Runs `doc-updater` over `docs/inbox/` |

### Docs folder (`docs/`)

- `roadmap.md`: current phase and gates, mirrored from the spec.
- `architecture/`: one page per component (scan pipeline, data build, frontend).
- `decisions/`: numbered decision records, starting with `0001-web-app-first.md`, `0002-sqlite-two-files.md`, `0003-rapidocr-default.md`.
- `contracts/api.md`: the API contract in prose, next to the OpenAPI snapshot.
- `runbooks/`: deploy, rollback, rotate a key, rebuild data by hand, the manual phone test checklist.
- `plans/` and `inbox/`: working files from `/plan` and session notes.

### Workflow per task

1. `/plan` → review the plan before any code.
2. Implement on a branch; hooks keep each edit formatted and tested.
3. `just ci` (plus `/eval` if matching changed).
4. `/review` → fix findings → open the PR; merge when `ci.yml` is green.
