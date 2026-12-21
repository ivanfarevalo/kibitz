# Compute options: free and paid (researched 2026-12-20)

A reference for when Kibitz needs compute beyond the laptop: where the always-on API, object
storage, GPU experiments and Kubernetes practice could run, with the **free** options first.
It complements [platform.md](platform.md) (hardware, the ~$20/month AWS budget, guardrails).

> Free tiers change often, and several figures below come only from third-party write-ups.
> Each row says how well it is confirmed. Check the provider's page before building on it.
> **Confirmed:** the provider's own pricing page or docs. **Reported:** third-party sources only,
> or the provider's page was not reachable.

## What Kibitz needs

| Need | Shape | Notes |
|---|---|---|
| Always-on API (Stage 2) | FastAPI container, CPU only, a 44 MB read-only SQLite index | Mostly waits on the Claude API (~5–10 s a scan); little CPU |
| Vision reads | Anthropic API calls, not our compute | Haiku 5.5 on tiles ≈ $0.0013 a photo ([experiment](experiments/2026-12-20-recognition-on-netflix-photos.md)) |
| Object storage | Photos, poster corpus, eval runs, index snapshots | Gigabytes, not terabytes |
| GPU experiments (Stage 1+) | Open VLMs, poster embeddings, YOLO/CLIP/LoRA fine-tuning | Batch and time-boxed; never always-on |
| Kubernetes practice (Stage 3) | A cluster to break and rebuild | Learning, not production traffic |

## 1. AWS

New accounts since July 2025 choose a **Free plan** or a **Paid plan**. **Confirmed** (AWS
announcement): $100 credit at sign-up, plus up to $100 more earned by trying services such as
EC2 and Bedrock. The Free plan ends 6 months after sign-up or when the credits run out,
whichever comes first. AWS never charges a Free plan account; it closes the account unless it
is upgraded to the Paid plan, which keeps any remaining credits. Sources disagree on whether
credits expire at 6 or 12 months.

**Always Free** allowances apply on both plans and don't expire:

| Service | Monthly allowance | Status |
|---|---|---|
| Lambda | 1M requests + 400,000 GB-seconds; no GPU; 15-min max run | Confirmed |
| DynamoDB | 25 GB storage, 25 read + 25 write capacity units | Confirmed |
| SQS / SNS | 1M requests / 1M publishes | Confirmed |
| CloudFront | 1 TB out, 10M requests | Confirmed |
| Data transfer out (general) | 100 GB | Reported |
| Cognito (Lite, Essentials) | **10,000** monthly active users; 50 for SAML/OIDC users; Plus has no free tier | Confirmed |

**Not free after the credits:**

| Item | Price (us-east-1, on-demand) | Status |
|---|---|---|
| EC2 / Lightsail | No Always Free VM. Lightsail from ~$3.50–5/mo; t4g.small ~$12/mo | Reported |
| S3 Standard | ~$0.023/GB-month, plus requests and egress | Confirmed |
| g4dn.xlarge (T4 16 GB) | ~$0.53/hr; spot ~$0.23–0.25/hr (interruptions over 20%) | Reported |
| g6.xlarge (L4 24 GB) | ~$0.80/hr; spot ~$0.35–0.42/hr | Reported |
| SageMaker ml.g4dn.xlarge | ~$0.74/hr | Reported |

Corrections to the list this doc started from:

- **Cognito:** 10,000 free MAUs, not 50,000. 50,000 applies only to user pools created on or
  before 2024-11-22 and kept on Lite (reported).
- **GPUs on a Free plan account aren't realistic.** New accounts start with a GPU vCPU quota of
  0, so a quota increase is needed before any G or P instance can launch. The Free plan also
  limits instance types and blocks services that burn credits fast (reported). Request the G
  quota early, days before an experiment needs it.

## 2. Object storage

All three work with the same `boto3` code; switching means changing the endpoint, keys and
region.

| Provider | Free | After that | Status |
|---|---|---|---|
| Cloudflare R2 | 10 GB-month, 1M Class A ops (writes, lists), 10M Class B ops (reads), Standard storage only | $0.015/GB-month; **egress always free** | Confirmed |
| Backblaze B2 | First 10 GB; egress free up to 3x average stored data | $6.95/TB-month; $0.01/GB egress beyond 3x; API calls free on pay-as-you-go | Confirmed |
| AWS S3 | None after the credits | ~$0.023/GB-month, ~$0.09/GB egress | Confirmed |

For Kibitz, R2 fits public assets well: posters and photos served to the phone, since egress is
free. S3 stays the choice wherever the AWS learning goal matters (IAM, events, Lambda
triggers); at our scale it costs cents.

## 3. Free CPU compute and hosting outside AWS

| Option | Free allowance | Catch | Status |
|---|---|---|---|
| Oracle Cloud Always Free | Ampere A1 Arm VM: 4 OCPU / 24 GB, or **2 / 12 after a reported June 2026 cut**; 2 AMD micro VMs | Idle VMs are reclaimed after 7 days below 20% CPU, network and memory (p95); home region only; reports of sudden account bans | Reported (allowance conflicts) |
| Google Cloud | 1 e2-micro VM (US regions); Cloud Run 2M requests/mo; one free GKE Autopilot or zonal cluster (management fee waived; nodes still cost money); $300 credit for 90 days | e2-micro is tiny (1 GB RAM) | Confirmed |
| Cloudflare Workers | 100,000 requests/day; Workers AI 10,000 Neurons/day | Not Python/FastAPI-shaped; some large AI models need the paid plan since 2026-07-28 | Confirmed |
| Render / Koyeb / Railway | Free web services that sleep when idle; Railway gives $5 credit | Cold starts; card requirements vary (Koyeb reportedly needs one since Feb 2026) | Reported |
| GitHub Actions | Standard runners unlimited on **public** repos; 2,000 min/mo on private repos | CI only, not hosting | Confirmed |
| GitHub Codespaces | 120 core-hours + 15 GB-month per month (≈60 h on 2 cores) | Dev environments only | Confirmed |

## 4. GPUs

### Free

| Platform | Hardware | Free allowance | Catch | Status |
|---|---|---|---|---|
| **Our RTX 3070 PC** | RTX 3070, 8 GB | Unlimited (electricity) | 8 GB VRAM: small or 4-bit models; reachable from outside only through a tunnel (Cloudflare Tunnel or Tailscale, both free) | Owned |
| Kaggle Notebooks | 2x T4 (16 GB each); TPU v5e-8 | ~30 GPU-h/week (a floor; varies), ~20 TPU-h/week; sessions up to 12 h GPU, 9 h TPU | Phone verification; limits unpublished; **P100 reportedly retired 2026-09-15** (blogs only) | Reported |
| Google Colab (free) | Usually a T4 | Unpublished, varies | ~90 min idle disconnect, ~12 h session cap (reported); throttled after heavy use | Confirmed that limits are unpublished |
| Modal Starter | T4 up to H100, billed per second | $30/month credit (≈50 T4-hours at ~$0.59/h, fewer once CPU and memory are counted) | Card on file reportedly needed for the full $30; credits reset monthly; set a spend limit | Confirmed ($30); reported (T4 rate, card) |
| Hugging Face ZeroGPU | Shared data-centre GPU (has changed over time; check the docs) | 2 min/day signed out, **5 min/day** free account, 40 min PRO; resets 24 h after first use | Gradio Spaces demos with short calls, not training | Confirmed (quota) |
| Lightning AI | Free plan: one CPU Studio, restart every 4 h | **No free GPU credits** since 2026-12-11 (one report); GPUs from ~$0.55/h | Single third-party source | Reported |

### Paid, by the hour (for time-boxed runs)

| Provider | Example | Price | Status |
|---|---|---|---|
| Vast.ai (marketplace) | RTX 4090 24 GB | ~$0.15–0.50/h, depending on host | Reported |
| RunPod Community Cloud | RTX 4090 | ~$0.34/h (Secure Cloud ~$0.69–0.74) | Reported |
| AWS spot | g4dn.xlarge (T4) / g6.xlarge (L4) | ~$0.23 / ~$0.35–0.42 per hour | Reported |
| Modal (beyond credits) | T4 | ~$0.59/h + CPU/memory, scale to zero | Reported |

Marketplace and spot machines can vanish mid-job: checkpoint anything over an hour.

## Suggested fit for Kibitz

| Need | First choice | Why | Fallback |
|---|---|---|---|
| Always-on API | **AWS Lambda** (container image + function URL) | Always Free covers it: at 1 GB memory and ~8 s a scan (mostly waiting on Claude), 400,000 GB-s ≈ 50,000 scans/month. The 44 MB index fits in the image. Request bodies are capped at 6 MB, so the phone must shrink photos first. | Small Graviton EC2 or Lightsail (~$4–12/mo); Oracle A1 or Cloud Run for $0 |
| Storage | S3 (learning) or R2 (free public egress) | Same `boto3` code either way | B2 |
| GPU, everyday | RTX 3070 at home | Free, no quotas; already the plan in platform.md | — |
| GPU, larger than 8 GB or batch | Kaggle (2x T4, ~30 h/week) | Free; good for poster embeddings and eval runs | Vast.ai or RunPod 4090 for a few dollars |
| Model serving experiments | Modal ($30/month credit) | Per-second, scale-to-zero GPU endpoints: the serving lessons without managing nodes | AWS g4dn spot (needs the GPU quota) |
| Public demo | HF ZeroGPU Space | Free, shareable | — |
| Kubernetes practice | kind/k3d locally, k3s on the 3070 PC | Free, with a GPU node | Oracle A1 (k3s), GKE free cluster on the $300 credit, EKS time-boxed |

Before picking an AWS plan: check whether our account is on the Free or Paid plan, and request
the G-instance quota early. A Free plan account closes at 6 months unless it is upgraded.

## Sources

- AWS: [Free Tier credits announcement](https://aws.amazon.com/about-aws/whats-new/2025/07/aws-free-tier-credits-month-free-plan/), [Cognito pricing](https://aws.amazon.com/cognito/pricing), [AWS Free Tier 2026 (Builder Center)](https://builder.aws.com/content/3IQ2c19Fk9N0wQdSXz5zvpp4QwK/aws-free-tier-2026-whats-free-and-how-to-start), [free plan test (Classmethod)](https://dev.classmethod.jp/en/articles/try-new-aws-free-tier-2025/), [free tier overview (Fastero)](https://fastero.com/blog/aws-free-tier), [GPU instance guide (Thunder Compute)](https://www.thundercompute.com/blog/ec2-gpu-instances), [g4dn.xlarge (DoiT)](https://www.doit.com/compute/spot/us-east-1/g4dn.xlarge), [g6.xlarge (DoiT)](https://www.doit.com/compute/spot/us-east-1/g6.xlarge), [g4dn.xlarge (Holori)](https://calculator.holori.com/aws/ec2/g4dn.xlarge/us-east-1)
- Storage: [Cloudflare R2 pricing](https://developers.cloudflare.com/r2/pricing/), [Backblaze B2 pricing](https://www.backblaze.com/cloud-storage/pricing)
- Hosting: [Google Cloud free features](https://docs.cloud.google.com/free), [Cloudflare Workers pricing](https://developers.cloudflare.com/workers/platform/pricing/), [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/), [Workers AI models on the paid plan (2026-07-28)](https://developers.cloudflare.com/changelog/post/2026-07-28-models-require-workers-paid/), [Oracle Always Free after the cut (Hanoo)](https://hanoo.io/blog/free-vps-hosting-oracle-always-free), [Oracle reclamation (DEV)](https://dev.to/yuanqiang_leng_79a0c309a2/oracle-cloud-free-tier-reclamation-sudden-account-bans-nov-2026-the-15-minute-zero-data-loss-oh), [free hosting tiers (flaviocopes)](https://flaviocopes.com/hosting-free-tiers.md), [free Docker hosting (SnapDeploy)](https://snapdeploy.dev/blog/free-docker-hosting-2026-platforms-compared), [GitHub Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions), [Codespaces billing](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces)
- GPUs: [Kaggle GPU tips](https://www.kaggle.com/page/GPU-tips-and-tricks), [Kaggle limits (Fastero)](https://fastero.com/blog/kaggle-notebooks), [Colab FAQ](https://research.google.com/colaboratory/faq.html), [Colab alternatives (Spheron)](https://www.spheron.network/blog/google-colab-alternatives-8-gpu-clouds-compared-2026/), [Modal pricing](https://modal.com/pricing), [Modal pricing 2026 (Activepieces)](https://www.activepieces.com/blog/modal-labs-pricing-2026-gpu-rates-plans-and-credits), [ZeroGPU docs](https://huggingface.co/docs/hub/spaces-zerogpu), [Lightning AI free tier (Fastero)](https://fastero.com/blog/lightning-ai-studio), [GPU pricing RunPod vs Vast.ai (Spheron)](https://www.spheron.network/blog/gpu-cloud-pricing-comparison-runpod-vs-vastai-2026/), [cloud GPU pricing (Hostinger)](https://www.hostinger.com/my/tutorials/cloud-gpu-pricing/)
