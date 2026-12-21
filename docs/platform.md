# Platform, hardware and budget

## Hardware

| Machine | Use it for | Limits |
|---|---|---|
| MacBook Air M2, 8 GB | Day-to-day development, running the API and tests, light Compose stacks | 8 GB is tight for a local Kubernetes cluster plus Postgres, Kafka and Grafana; keep heavy stacks elsewhere |
| PC with RTX 3070 (8 GB VRAM), Ubuntu (upgrading 20.04 → 24.04 LTS for current CUDA and drivers) | GPU inference experiments, embedding the poster corpus, fine-tuning (YOLO, CLIP, LoRA on small VLMs), local Kubernetes cluster with a GPU node | 8 GB VRAM: small models, 4-bit quantisation for VLMs; not reachable by production traffic |

## Budget: about $20/month on AWS

The rule: **a small always-on footprint, plus time-boxed experiments that are torn down.**
Everything is created with Terraform so tearing down and recreating is one command.

> Prices below are approximate and change; check the AWS pricing pages before relying on them.
> Free tiers, other clouds and GPU platforms: [compute-options.md](compute-options.md).

| Item | Rough cost | Approach |
|---|---|---|
| Always-on app (Stage 2) | ~$5–15/mo | Cheapest option that works, chosen by ADR: a small Graviton EC2 with Compose + Caddy, vs ECS Fargate, vs Lambda (container image + function URL, scales to zero) |
| EKS control plane | ~$0.10/hr (~$73/mo if left on) | **Never always-on.** Spin up for a few hours per experiment, then destroy |
| Application Load Balancer | ~$16+/mo | Avoid for the always-on app; use in EKS experiments only |
| NAT Gateway | ~$32+/mo | Avoid: public subnets with tight security groups for this project |
| Public IPv4 address | ~$3.60/mo each | Keep the count low |
| S3, SQS, ECR | Cents at this scale | Use freely; lifecycle rules on S3 |
| Vision LLM API calls | Depends on model and scan count | Cached per title; budget per experiment in the write-up |

Guardrails (Stage 0, before anything is deployed):

- AWS Budgets alerts at $10 (forecast) and $20 (actual), sent to email.
- MFA on the root account; daily work through an IAM Identity Center (SSO) or admin user.
- Every resource tagged `project=kibitz`; a `just aws-cost` recipe later.
- New accounts may get AWS Free Tier credits; check what this account has (Free or Paid plan:
  a Free plan account closes after 6 months unless upgraded; see [compute-options.md](compute-options.md)).

## Hosting path

1. **Local:** Docker Compose on the Mac.
2. **AWS v1:** cheapest always-on option (Stage 2 ADR); Terraform, ECR, CD from GitHub Actions
   using OIDC (no long-lived AWS keys in GitHub).
3. **Kubernetes, local:** k3d/kind (or k3s on the GPU PC).
4. **Kubernetes, AWS:** time-boxed EKS experiments with Karpenter/KEDA, then torn down.
