# 0001. Run Kibitz as two tracks, product first

- **Status:** accepted
- **Date:** 2026-11-29

## Context

Kibitz has two goals: a useful app for me and a few friends, and a lab for interview-ready
experience in system design, deployment, scaling, orchestration and model serving
([vision.md](../vision.md)). The original spec optimised only for the first goal (lean, free
tier). Optimising only for the second risks a scalable platform around a product that doesn't
work.

## Decision

Two tracks, sequenced **product first**: each roadmap stage ships something usable, and the
platform experiments (queues, Kubernetes, autoscaling, model serving) use the real app as their
workload. Platform complexity is added deliberately, one documented experiment at a time,
each with a measurement and a write-up.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Lean product only (original spec) | Fast, free | Little to show for deployment, scaling and system design |
| Platform first | Infra skills early | Load-testing and scaling an app that doesn't recognise titles yet is hollow; no real workload to shape the design |
| **Product first, then platform** | Real workload and real data drive the design; always something to demo | Platform work starts later |

## Consequences

- Stage 0–2 stay simple enough to ship; Stage 3+ intentionally adds infrastructure.
- Every infrastructure addition needs an experiment write-up in `docs/experiments/`.
- Budget is about $20/month on AWS, so big infrastructure (EKS, GPUs) runs time-boxed.
