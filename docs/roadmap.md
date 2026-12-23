# Roadmap

**Current stage: 1 · Recognition lab**

Product first, then platform: each stage ships something usable, and later stages use the real
app as the workload. Don't start a stage until the previous gate passes. Each stage lists its
product work and the learning goals it exercises ([vision.md](vision.md)).

## Stage 0 · Foundations

Repo, workflow and a containerized skeleton, so every later change lands on solid ground.

- [x] Monorepo: `backend/` (uv, FastAPI), `docs/`, `lab/`
- [x] App factory, typed settings, `/api/v1/health`, consistent error shape
- [x] Ruff, Pyright, pytest (no-network), pre-commit, gitleaks
- [x] Multi-stage Dockerfile (non-root, healthcheck), Compose, justfile
- [x] GitHub Actions CI, Dependabot, PR template; Claude Code `CLAUDE.md` + hooks
- [x] GitHub repo with branch protection on `main` (CI must pass, squash merge)
- [ ] AWS account hygiene: MFA on root, an admin IAM user/SSO, **AWS Budgets alerts at $10 / $20**

**Gate:** `just ci` green locally and on GitHub; image runs and `/health` answers.
**Learning:** CI/CD basics, container build best practices.

## Stage 1 · Recognition lab

Find out what actually works for recognising titles, with numbers. See [lab/README.md](../lab/README.md).

- [x] Annotator for labelling: tile boxes, screen corners, OCR pre-fill, IMDb search (`just annotate`, [ADR 0007](decisions/0007-annotator-and-label-schema-v2.md))
- [x] Tile pre-fill: tiles and titles carried from other shots of the same screen, rows' grid filled in ([write-up](experiments/2026-12-23-tile-proposals.md)): tiles found 81% → 89%, 0 wrong carried titles
- [ ] Labelled dataset: 30+ TV photos and a few short clips across Netflix, Prime, Disney+, Max
- [x] Title index: IMDb datasets → SQLite/FTS5 trigram, `normalize` + fuzzy matching, `/lookup`,
      nightly rebuild ([ADR 0005](decisions/0005-title-index-sqlite-trigram.md))
- [x] Lookup: recent releases under 500 votes, year and movie/series hints from readers ([ADR 0009](decisions/0009-lookup-hints-and-recent-titles.md))
- [ ] Lookup follow-ups: roman numerals, faster candidate search, `kind` on `/lookup`
- [x] `Recognizer` interface + eval harness: precision, recall, p50/p95 latency, cost per scan
      ([ADR 0006](decisions/0006-recognition-interfaces-and-metrics.md); `just eval-recognizer`)
- [x] OCR baseline: RapidOCR → UI-text filter → lookup (`just eval-recognizer rapidocr`); numbers wait on photos
- [x] Vision LLM: Claude via `claude -p` for development (`just eval-recognizer claude-cli`, [ADR 0008](decisions/0008-claude-vision-via-cli-for-development.md)); API reader for deployment later
- [x] Crop to the TV before reading (`just eval-recognizer claude-crop`, [ADR 0010](decisions/0010-crop-to-the-screen-before-reading.md)): Haiku 83% → 88% found
- [ ] Strategies: open vision model on the RTX 3070 · artwork matching: image embeddings of tiles
      against a gallery of title artwork, combined with OCR and year/kind hints in one score, with
      Haiku only on unsure tiles
- [ ] Voice: Web Speech API vs Whisper, feeding the same matcher
- [ ] ADR choosing the default strategy (and fallback) from the results

**Gate:** one strategy meets 4/5 recall with high precision on the dataset, within budget.
**Learning:** eval-driven ML, vector search, CPU vs GPU inference (RTX 3070), API vs self-hosted cost.

## Stage 2 · Product v1

The first version friends can use.

- [ ] Frontend: camera page, frame loop (one request in flight, change detection), List mode
- [ ] Voice mode in the UI
- [ ] Ratings: OMDb (RT) with caching; access code; rate limit
- [ ] Deploy to AWS on the cheapest sensible path (ADR: single EC2 + Compose vs ECS Fargate vs Lambda)
- [ ] Terraform for everything deployed; CD from `main`; nightly IMDb build in GitHub Actions
- [ ] Web manifest; send the link to friends

**Gate:** works on a real TV for 3 friends; monthly cost inside budget.
**Learning:** AWS fundamentals, IaC, CD, HTTPS/DNS, secrets management.

## Stage 3 · Split, observe, load-test

Turn the monolith into a hybrid where the workload says so.

- [ ] Observability first: OpenTelemetry traces, Prometheus metrics, Grafana dashboards, structured logs
- [ ] Load tests (k6 or Locust): find the bottleneck and the breaking point of v1
- [ ] Extract recognition workers behind a queue; measure added latency vs throughput
- [ ] Async enrichment (OMDb) via queue; results pushed to the client (WebSocket/SSE)
- [ ] Postgres + pgvector, Redis cache, S3 for posters, frames (opt-in) and model weights
- [ ] Optional: event log (Kafka/Redpanda) of scans and corrections as a training dataset

**Gate:** before/after load-test numbers and traces in an experiment write-up.
**Learning:** service boundaries, queues vs brokers vs logs, caching, horizontal vs vertical.

## Stage 4 · Kubernetes

- [ ] Local cluster (kind/k3d; GPU machine as a node), Helm charts for each service
- [ ] HPA on CPU for the API; KEDA on queue depth for workers, including scale-to-zero
- [ ] EKS via Terraform as a time-boxed experiment (spin up, load-test, tear down)
- [ ] GitOps with Argo CD

**Gate:** demo of workers scaling up under load and back to zero, with dashboards.
**Learning:** orchestration, autoscaling, cluster cost, GitOps.

## Stage 5 · Models

- [ ] Use the best (expensive) recogniser to label frames; distill into a small model
- [ ] Fine-tune where it pays: tile detector (YOLO), embedding model, or a small VLM (LoRA) on the RTX 3070
- [ ] Model serving comparison (e.g. BentoML / Triton / vLLM), CPU vs GPU, serverless GPU
- [ ] Model registry and versioned rollouts

**Gate:** distilled model within a few points of the teacher at a fraction of the cost.
**Learning:** training, distillation, serving, GPU scaling.

## Stage 6 · AR mode

- [ ] Badges over each title, `object-fit: cover` mapping, easing, motion-sensor nudging
- [ ] Optional: in-browser tile tracking between server scans
