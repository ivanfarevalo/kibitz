# Vision and goals

Kibitz is a phone web app: point the camera at the TV while browsing a streaming service and
see IMDb and Rotten Tomatoes scores for the titles on screen, with no typing. It is also a
deliberate engineering lab: the vehicle for hands-on, interview-ready experience in system
design, deployment, scaling and model serving.

Both goals are first-class. When they pull in different directions, the tie-breaker is:
**build the product first, then use it as the real workload for the platform experiments.**

## Product goals

**Problem.** Streaming menus show a poster and a title but no trustworthy rating. Checking each
title means opening IMDb and typing, which is slow enough that browsing stalls.

**Experience.** Live camera view with a translucent list docked on the left: titles appear as
they're recognised, with IMDb and RT scores, colour-coded. Later, badges drawn over each title
(AR-style). A voice mode lets you say titles aloud as an alternative input.

**Success criteria (v1)**

- Pointed at a streaming row, the correct title and IMDb score for at least 4 of 5 visible titles.
- **Precision over recall:** a wrong rating on the wrong movie is worse than no rating.
- A new title appears within about 2 seconds of entering the frame; seen titles are instant.
- Friends use it by opening a link; no install.

**Scope.** Personal and showcase: me and a few friends. Not commercial, not on an app store.
That scope is what makes self-hosted IMDb data and OMDb's RT scores acceptable. IMDb has asked
commercial apps to remove its ratings, so staying non-commercial is deliberate.

**Out of scope for now:** accounts, watchlists, recommendations, "where to watch", non-English
titles, native app.

## Learning goals

Each one should end with something I can demo and explain, ideally with a measurement and a
written decision (ADR) behind it.

| Area | What I want to be able to speak to |
|---|---|
| System design | Monolith vs microservices vs hybrid; finding the seams; sync vs async; latency budgets |
| Scaling | Horizontal vs vertical; stateless services; scaling on CPU vs queue depth; scale-to-zero |
| Containers | Multi-stage images, non-root, image size, build caching, registries |
| Orchestration | Kubernetes: deployments, services, ingress, HPA, KEDA, Helm, GitOps |
| Messaging | Queues vs brokers vs event logs (SQS, RabbitMQ/NATS, Kafka/Redpanda); backpressure; idempotency |
| Data | Relational (Postgres), vector search (pgvector), cache (Redis), object storage (S3) for unstructured data |
| Cloud (AWS) | IAM, VPC basics, ECR, ECS/EKS, S3, SQS, budgets; Terraform for all of it |
| ML in production | Model serving, CPU vs GPU inference, distillation and fine-tuning, eval-driven iteration |
| Reliability | Observability (metrics, traces, logs), load testing, SLOs, rollbacks, cost control |
| Engineering practice | CI/CD, tests, typed code, code review, decision records |

## Working principles

- **Every component earns its place with a reason and a number.** "I wanted to learn Kafka" is
  fine, if paired with "and here's what it cost compared with the simpler option."
- **Experiments are cheap to start and cheap to stop.** Tear down cloud resources after use.
- **Write it down.** Decisions go in `docs/decisions/`, experiments in `docs/experiments/`.
