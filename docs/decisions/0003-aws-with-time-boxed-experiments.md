# 0003. Host on AWS with a small always-on footprint and time-boxed experiments

- **Status:** accepted
- **Date:** 2026-11-29

## Context

AWS appears most often in job postings, so it's the most valuable cloud to learn. The budget is
about $20/month. Several AWS building blocks cost more than that if left running: an EKS control
plane (~$73/month), a NAT Gateway (~$32/month), an Application Load Balancer (~$16/month).
A local RTX 3070 machine is available for GPU work.

## Decision

- AWS is the cloud. All resources are defined in Terraform and tagged `project=kibitz`.
- The always-on app uses the cheapest sensible option (chosen by ADR in Stage 2).
- Expensive pieces (EKS, load balancers, GPU instances) run only during time-boxed experiments
  and are destroyed afterwards.
- GPU training and heavy inference experiments run on the local RTX 3070 by default.
- AWS Budgets alerts are set up before anything is deployed.

## Alternatives considered

| Option | Pros | Cons |
|---|---|---|
| Fly.io / Render | Simplest, near-free | Hides the infrastructure I want to learn |
| GCP (GKE Autopilot) or Oracle free tier | Cheaper Kubernetes | Less job-market relevance than AWS |
| **AWS, time-boxed** | Most relevant; real IAM, VPC, ECS/EKS, S3, SQS | Must actively manage cost |

## Consequences

- Terraform from the first deployment, so destroy and recreate is cheap.
- Every experiment write-up records what it cost.
- CD uses GitHub OIDC to assume an AWS role; no long-lived AWS keys in GitHub.
