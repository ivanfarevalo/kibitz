# Kibitz

Phone web app: point the camera at the TV, see IMDb and Rotten Tomatoes scores for the titles
on screen. Also a deliberate learning lab for system design, deployment, scaling and model
serving: see `docs/vision.md`. Current stage and checklists: `docs/roadmap.md`.

## Map

- `backend/`: FastAPI modular monolith (uv project). Layers point inward only:
  `api/` → `services/` → `domain/`; adapters implement Protocols in `ports.py`;
  `main.py` (`create_app`) is the only place that picks concrete adapters.
- `domain/` is pure: never import FastAPI, httpx, sqlite3, onnxruntime or other I/O there.
- Lab data and experiments (Stage 1) live outside git, in the folder `LAB_DIR` (`.env`) points at
  (`data/screens/<service>/`, `experiments/<date>_<name>/`; unset: `lab/`, gitignored). `lab/README.md`
  documents the layout and label format.
- `tools/annotator/`: dev-only labelling tool (own uv project; imports `kibitz` by path). Never
  part of the product image. `just annotate`, `just check-annotator`.
- `docs/`: vision, roadmap, architecture, engineering conventions, platform/budget, ADRs
  (`decisions/`), experiment write-ups (`experiments/`). `docs/archive/` is superseded.

## Commands

`just` lists everything. Main ones: `just dev`, `just test`, `just lint`, `just fix`, `just ci`
(everything CI runs), `just up` (Compose), `just build-index` (IMDb → `backend/data/imdb.db`),
`just eval-lookup` (accuracy on the real index), `just eval-recognizer NAME` (score a
recognizer on `<lab>/data/screens`; `--experiment NAME` files the run under that experiment). In `backend/`: `uv run pytest`, `uv run pyright`.

- uv only: `uv add` / `uv add --dev`. Never pip or poetry.
- Done means `just ci` passes.

## Rules

- Follow `docs/engineering.md` (conventions, error shape, testing rules).
- Tests never touch the network (pytest-socket enforces it). Fakes over mocks. The one live
  `claude -p` test runs only with `KIBITZ_LIVE_CLAUDE=1`; never enable it in CI.
- `ClaudeCliReader` (`claude -p` on the developer's subscription) is for development and
  evaluation only; anything deployed must use the Anthropic API with its own credentials.
- Every API failure uses `{"error": {"code", "message"}}`; domain errors subclass `KibitzError`.
- Precision over recall: when unsure about a match, don't show it.
- Any change to `normalize`, `matching` or the index build runs `just eval-lookup` (after
  `just build-index` if the build changed) and reports the delta. Zero wrong matches is a hard
  rule; recall may not drop. Thresholds live only in `MatchPolicy`.
- Tracked docs are outward-facing: vision, roadmap, architecture, engineering, platform, ADRs and
  experiment write-ups with results. Plans, brainstorms, scratch scripts and run outputs go in the
  lab folder, never in git; tracked docs never link to them.
- Docs change in the same commit as the code they describe. Significant decisions get an ADR
  (`docs/decisions/`, copy `0000-template.md`); experiments get a write-up with numbers and cost.
- Conventional Commits, small commits, branch + PR (squash merge).
- No AI attribution in commits or PRs: no `Co-Authored-By`, `Claude-Session` or
  "Generated with" lines. Commits and PRs are authored by Ivan alone.

## Ask first

Before adding a dependency, changing the API contract or a database schema, touching auth or
rate limiting, or creating anything in AWS that costs money (budget is about $20/month; EKS,
load balancers, NAT gateways and GPU instances only in time-boxed experiments, then destroyed).

## Secrets

Never read `.env` (a hook blocks it). Keep `.env.example` in sync with `config.py`; the user
fills `.env`.
