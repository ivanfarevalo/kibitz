# 0006. Recognition interfaces and evaluation metrics

- **Status:** accepted
- **Date:** 2026-12-09

## Context

[ADR 0004](0004-pluggable-recognizers-and-one-eval.md) chose pluggable recognition strategies
scored by one harness. Building it needed three concrete answers: what interface a strategy
implements, how text-based strategies (OCR, vision LLMs) reuse the title lookup, and exactly
how "precision first" is measured, including partial or imperfect labels.

## Decision

**Two ports.**
- `TextReader.read(image) -> TextReading` for strategies that produce text (OCR, a vision model
  asked to list titles): text regions with confidence, an optional 0–1 box, and the cost.
- `Recognizer.recognize(image) -> Recognition` for every strategy, end to end: titles (IMDb ID,
  confidence, box, source text), cost, and text that matched nothing. It's what the harness
  scores. Poster-image search implements it directly.
- `TextLookupRecognizer` composes any `TextReader` with `LookupService`. A title's confidence is
  reader confidence × match confidence; duplicates keep the most confident read.

**Metrics** (`domain/evaluation.py`), per frame against the labelled IMDb IDs:
- true positive = labelled and found; **false positive = found but not labelled ("wrong")**;
  false negative = labelled but missed.
- Precision and recall are micro-averaged over all frames. Precision is undefined (`None`) when
  nothing was reported; it's never silently 0 or 1.
- Also reported: per streaming service, a confidence-threshold sweep (to choose a cut-off),
  latency p50/p95/max, and total and per-frame cost.
- A recognizer that raises on a frame scores as finding nothing there, with the error recorded:
  one bad frame never aborts a long, possibly paid, run.

**Harness checks itself.** `oracle` (knows the labels) must score precision = recall = 1, and
`null` (finds nothing) must score recall 0 with undefined precision.

**Outputs.** A text summary, and a full JSON report in `lab/runs/` (gitignored) with every frame's
found, wrong and missed titles. Wrong matches are listed for review, because a "wrong" title may
be a real one the label forgot.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| One port (`Recognizer` only), each text strategy does its own lookup | Simplest | OCR and vision adapters would each duplicate matching logic and drift |
| Score text, not titles (e.g. string similarity to the labels) | No index needed | Doesn't measure what users see: the right rating on the right title |
| Macro-averaged (per-frame mean) precision/recall | Treats busy and sparse frames equally | Noisy with few titles per frame; micro is standard and easier to explain |
| **Two ports + title-level micro metrics** | Shared matching; measures the real outcome | Labels must list IMDb IDs, which takes a little more effort |

## Consequences

- New strategies are one adapter plus one line in the CLI's recognizer registry.
- Boxes are carried but not scored yet; a localization metric comes with AR mode (Stage 6).
- Label quality bounds the metrics: missing labels inflate false positives. The wrong-match list
  makes these easy to find and fix.
