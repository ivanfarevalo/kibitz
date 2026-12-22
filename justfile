# Every common task, one short command. `just` lists them.
# Loads .env into the environment for recipes (the app only reads real env vars).
set dotenv-load := true

default:
    @just --list

# First-time setup: Python deps, git hooks, and .env linked into existing worktrees
setup:
    cd backend && uv sync
    cd tools/annotator && uv sync
    uvx pre-commit install --install-hooks --hook-type pre-commit --hook-type pre-push --hook-type post-checkout
    scripts/link-env.sh --all

# API with auto-reload on http://localhost:8000 (docs at /docs)
dev:
    cd backend && uv run uvicorn --factory kibitz.main:create_app --reload

# Backend tests with coverage (same as CI: skips the real-index eval)
test *args:
    cd backend && uv run pytest -m "not real_index" --cov --cov-report=term-missing {{args}}

# Build the title index from IMDb's datasets into backend/data/imdb.db (~1 min after download)
build-index *args:
    cd backend && uv run python -m kibitz.indexing {{args}}

# Lookup accuracy and latency against the real index (run build-index first)
eval-lookup:
    cd backend && uv run pytest -m real_index -s -q

# Label TV photos: imports <lab>/data/inbox, then serves the annotator on http://127.0.0.1:8010
annotate *args:
    cd tools/annotator && uv run kibitz-annotator {{args}}

# Lint, type-check and test the annotator tool (tools/annotator)
check-annotator:
    cd tools/annotator && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run pytest -q

# Score a recognizer on <lab>/data/screens; report JSON goes to <lab>/experiments/<--experiment or scratch>/runs/
# (<lab> is LAB_DIR from .env, else lab/; oracle/null check the harness)
eval-recognizer name *args:
    cd backend && uv run python -m kibitz.evaluation --recognizer {{name}} {{args}}

# Ask the running dev server for one title, e.g. just lookup "stranger things"
lookup title:
    curl -s --get "http://localhost:8000/api/v1/lookup" --data-urlencode "title={{title}}" | python3 -m json.tool

# Lint, format check and type check
lint:
    cd backend && uv run ruff check .
    cd backend && uv run ruff format --check .
    cd backend && uv run pyright

# Autofix lint and formatting
fix:
    cd backend && uv run ruff check --fix .
    cd backend && uv run ruff format .

# Build the production image, tagged with the current commit
docker-build:
    docker build --build-arg GIT_SHA=$(git rev-parse --short HEAD) -t kibitz:dev .

# Run the production image locally
docker: docker-build
    docker run --rm -p 8000:8000 kibitz:dev

# Local stack via Docker Compose
up:
    GIT_SHA=$(git rev-parse --short HEAD) docker compose up --build

# Run every pre-commit hook against all files
hooks:
    uvx pre-commit run --all-files

# Everything CI runs, in the same order
ci: lint test check-annotator docker-build
