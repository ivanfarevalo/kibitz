# 0002. Start as a modular monolith, split along measured seams

- **Status:** accepted
- **Date:** 2026-11-29

## Context

The app has parts with very different workload profiles: an I/O-bound API, CPU/GPU-bound
recognition, rate-limited enrichment calls and a nightly batch build. These are natural seams for
separate services eventually, but splitting before there is a working product or any load data
means guessing at boundaries and paying distributed-systems costs early.

## Decision

One Python package and one deployable, with strict internal layers (`api` → `services` →
`domain`, adapters behind Protocols in `ports.py`). Services are extracted in Stage 3, one at a
time, when a load test or trace shows the reason. The same image can run with different
entrypoints (API, worker), so the first split doesn't need a new codebase.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Microservices from day one | Shows the architecture early | Boundaries guessed; network, deployment and debugging overhead before any value |
| Unstructured monolith | Fastest start | Hard to split later; logic tangled with I/O |
| **Modular monolith** | Fast start; clean seams ready to split; pure core is easy to test | Requires discipline (layer rules) |

## Consequences

- Layer rules are documented in `architecture.md` and checked by review (import-linter can be
  added if violations appear).
- The Stage 3 write-up compares the monolith and the split version with load-test numbers,
  which is the interview story.
