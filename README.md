# Kibitz

Point your phone at the TV while browsing a streaming service and see IMDb and Rotten Tomatoes
scores for the titles on screen, with no typing.

Kibitz is also a hands-on engineering lab: the product is built first, then used as the real
workload for experiments in system design, scaling, Kubernetes, messaging and model serving on
AWS. Each experiment ends with numbers and a written decision.

- Why: [docs/vision.md](docs/vision.md)
- Where it's at: [docs/roadmap.md](docs/roadmap.md)
- How it fits together: [docs/architecture.md](docs/architecture.md)
- All docs: [docs/](docs/README.md)

## Quick start

Requirements: [uv](https://docs.astral.sh/uv/), [just](https://github.com/casey/just), Docker.

```sh
cp .env.example .env    # then edit (DATA_DIR, LAB_DIR for the lab)
just setup              # Python deps, git hooks, .env linked into worktrees
just dev                # http://localhost:8000/api/v1/health, docs at /docs
just ci                 # lint, types, tests, image build: same as CI
```

## Layout

```
backend/   FastAPI service (uv project): api → services → domain, adapters behind ports
lab/       recognition experiments and dataset protocol
docs/      vision, roadmap, architecture, engineering guide, ADRs, experiments
```

## Status

Stage 0 (foundations). Personal, non-commercial project.
