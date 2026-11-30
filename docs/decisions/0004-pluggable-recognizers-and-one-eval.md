# 0004. Pluggable recognition strategies scored by one eval harness

- **Status:** accepted
- **Date:** 2026-11-29

## Context

Recognising titles from a photo of a TV is the biggest product risk. Streaming tiles often show
titles as stylised logo art, photos of screens add glare and moiré, and services use their own
artwork. Candidate approaches differ wildly in accuracy, latency and cost: OCR, vision LLMs
(hosted or self-hosted), poster-embedding retrieval ("reverse image search"), fine-tuned or
distilled models, and voice input.

## Decision

- One `Recognizer` Protocol: input (frame or transcript) → candidate titles with confidence and
  box. Every approach is an adapter behind it.
- One eval harness scores every strategy on the same labelled dataset and reports
  **precision, recall, p50/p95 latency and cost per scan**.
- Precision is the primary metric; recall second. The default strategy and any fallback chain
  are chosen from eval results, recorded in an ADR, and re-checked whenever recognition changes.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Commit to OCR up front (original spec) | Simple, free | Likely weak on logo art; no comparison data |
| Commit to a vision LLM | Likely most accurate | Per-scan cost; nothing learned about the alternatives |
| **Pluggable + eval** | Decisions backed by numbers; strategies can be combined (cheap first, expensive fallback) | Up-front cost of the dataset and harness |

## Consequences

- The labelled dataset is a core asset; it lives in object storage, not git, once it grows.
- The eval doubles as a regression test in CI on `main`.
- Distillation (Stage 5) reuses the same harness to compare student and teacher models.
