# Architecture

This page describes what exists now and where it is heading. Update it in the same PR as any
structural change; the reasoning behind each change goes in an ADR.

## Now (Stage 0)

One container runs one FastAPI app: a modular monolith ([ADR 0002](decisions/0002-modular-monolith-first.md)).

```mermaid
flowchart LR
  phone[Phone browser] -- HTTPS --> api[FastAPI container<br/>/api/v1/health]
```

Inside the backend, dependencies point inward only:

```
api/  ──►  services/  ──►  domain/  (pure, no I/O)
                 └────►  ports.py  ◄── adapters/  (OCR, SQLite, OMDb, ...)
main.py is the only module that picks concrete adapters.
```

| Layer | Holds | Rule |
|---|---|---|
| `api/` | Routes, Pydantic schemas, error mapping, dependencies | Parse, call one service, map the result. No logic. |
| `services/` | Use cases, e.g. the scan pipeline | Orchestrates domain + ports |
| `domain/` | Normalise, filter, match, score | No FastAPI, httpx, sqlite3, onnxruntime. Pyright strict. |
| `ports.py` | Protocols: `Recognizer`, `TitleIndex`, `RatingsSource`, ... | Small, one or two methods each |
| `adapters/` | Concrete implementations of ports | The only code that talks to the outside world |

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
