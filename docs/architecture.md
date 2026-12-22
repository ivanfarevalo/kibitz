# Architecture

This page describes what exists now and where it is heading. Update it in the same PR as any
structural change; the reasoning behind each change goes in an ADR.

## Now (Stage 1, in progress)

One container runs one FastAPI app: a modular monolith ([ADR 0002](decisions/0002-modular-monolith-first.md)).
A batch job builds the title index from IMDb's datasets; the API opens it read-only
([ADR 0005](decisions/0005-title-index-sqlite-trigram.md)).

```mermaid
flowchart LR
  phone[Phone browser] -- HTTPS --> api[FastAPI container<br/>/api/v1/health, /api/v1/lookup]
  api -- read-only --> db[(imdb.db<br/>SQLite + FTS5 trigram)]
  imdb[datasets.imdbws.com] --> job[python -m kibitz.indexing<br/>nightly in GitHub Actions]
  job -- atomic swap --> db
```

**Lookup flow:** text → `normalize()` → candidates (exact name + trigram search, top 50) →
`matching.choose()` (token-sort similarity decides; votes, year and primary-name hits re-rank)
→ one confident match or `404 no_confident_match`.

**Recognition and evaluation** ([ADR 0006](decisions/0006-recognition-interfaces-and-metrics.md)):
every strategy is a `Recognizer` (frame → titles with confidence, box, cost). Text-based ones
(OCR, vision LLMs) implement `TextReader` and are joined to the lookup by
`TextLookupRecognizer`. `python -m kibitz.evaluation` scores any recognizer on the labelled
frames in `<lab>/data/screens/` (the lab lives outside git, at `LAB_DIR`): precision, recall,
per service, a confidence sweep, latency and cost, with a JSON report in the experiment's
`runs/` folder. The OCR baseline is `RapidOcrReader` → `keep_title_like` (drops UI text,
durations, numbers) → lookup. The vision LLM is `ClaudeCliReader` (`claude -p`, development
only, ADR 0008) → lookup; `claude-crop` first crops the photo to the TV with `ScreenCropReader`
(`detect_screen`, OpenCV), which wraps any `TextReader` and maps boxes back to the photo
([ADR 0010](decisions/0010-crop-to-the-screen-before-reading.md)).

Inside the backend, dependencies point inward only:

```
api/  ──►  services/  ──►  domain/  (pure, no I/O)
                 └────►  ports.py  ◄── adapters/  (OCR, SQLite, OMDb, ...)
main.py is the only module that picks concrete adapters.
```

| Layer | Holds | Rule |
|---|---|---|
| `api/` | Routes, Pydantic schemas, error mapping, dependencies | Parse, call one service, map the result. No logic. |
| `services/` | Use cases: `LookupService`, `TextLookupRecognizer`, `evaluate()` (later the scan pipeline) | Orchestrates domain + ports. Pyright strict. |
| `domain/` | `normalize`, `matching`, `text_filter`, `recognition` and `evaluation` types and metrics, errors | No FastAPI, httpx, sqlite3, onnxruntime. Pyright strict. |
| `ports.py` | Protocols: `TitleIndex`, `TextReader`, `Recognizer`, `LabeledDataset` (later `RatingsSource`) | Small, one or two methods each |
| `adapters/` | `SqliteTitleIndex`, `FolderDataset`, `RapidOcrReader`, `ClaudeCliReader` (+ shared `claude_vision`), `ScreenCropReader` + `screen_detect`, baseline recognizers (later Anthropic API reader, OMDb) | The only code that talks to the outside world |
| `indexing/` | Batch job: IMDb datasets → `imdb.db` | Entry point like `main.py`; reuses `domain.normalize` |
| `evaluation/` | CLI: score a recognizer, print and save the report | Entry point; its registry is the only place recognizers are wired |

## Target (Stage 3+)

A hybrid: one stateless API scaled horizontally, plus workers split off where the workload is
different. Every split needs a measurement behind it (load test or trace).

```mermaid
flowchart LR
  phone[Phone] -- "HTTPS / WebSocket" --> api

  subgraph cluster[Kubernetes / AWS]
    api[API gateway<br/>stateless, HPA on CPU]
    rec[Recognition workers<br/>CPU or GPU, KEDA on queue depth]
    enr[Enrichment worker<br/>rate-limited OMDb calls]
    q[(Queue)]
    api -- jobs --> q
    q --> rec
    q --> enr
  end

  subgraph data[Data]
    pg[(Postgres + pgvector<br/>titles, embeddings)]
    redis[(Redis<br/>cache)]
    s3[(S3<br/>posters, frames, models)]
  end

  rec --> pg
  rec --> s3
  api --> redis
  enr --> redis
  enr -- HTTPS --> omdb[OMDb / TMDb]

  gha[GitHub Actions<br/>nightly IMDb build,<br/>poster embedding batch] --> pg
  gha --> s3
```

| Component | Workload profile | Scales | Why it might be split |
|---|---|---|---|
| API | I/O-bound, stateless | Horizontally | Cheap replicas; latency-sensitive |
| Recognition | CPU/GPU-bound | Vertically (GPU) and on queue depth | Different hardware and scaling signal from the API |
| Enrichment | Rate-limited external calls | Small fixed pool | The queue enforces the OMDb rate limit |
| Data pipeline | Nightly batch | Fan-out jobs | Runs outside the request path entirely |

Open questions, answered by Stage 3 experiments: does a queue in the live scan path add
acceptable latency, or should the API call recognition synchronously over HTTP/gRPC?
WebSocket streaming of frames vs one POST per frame?
