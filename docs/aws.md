# AWS deployment and cost estimate

Status: Phase 0 draft · 2026-11-25. **Nothing is provisioned until Phase 10 and your explicit approval.** All prices here are **UNVERIFIED order-of-magnitude estimates** and must be recomputed with the AWS Pricing Calculator (ap-south-1) and current vendor pricing pages before Phase 10.

## 1. Deployment diagram (ap-south-1)

```mermaid
flowchart TB
  user((Users)) --> CF[CloudFront] --> S3W[(S3: web static)]
  user --> R53[Route 53] --> ALB
  plivo((Plivo)) -- HTTPS answer/webhooks --> ALB
  plivo <-- WSS audio --> ALB

  subgraph VPC["VPC 10.0.0.0/16 · 2 AZs"]
    subgraph Public
      ALB[ALB + ACM TLS<br/>idle timeout 4000 s]
      NAT[NAT Gateway ×1 non-prod]
    end
    subgraph Private
      API[ECS Fargate: api ×2]
      VE[ECS Fargate: voice-engine ×N<br/>scale on active sessions]
      WK[ECS Fargate: worker ×N<br/>scale on queue depth]
      BEAT[ECS Fargate: beat ×1]
      RDS[(RDS Postgres + pgvector<br/>Multi-AZ in prod)]
      EC[(ElastiCache Redis)]
    end
    S3EP[S3 gateway endpoint]
  end

  API & WK & VE --> NAT --> vendors((STT / LLM / TTS / Plivo REST))
  API & WK --> S3EP --> S3D[(S3: recordings, imports, docs, reports)]
  API & WK & VE --> RDS
  API & WK & VE --> EC
  SM[Secrets Manager] -.-> API & WK & VE & BEAT
  CW[CloudWatch Logs + Alarms] -.-> API & WK & VE
```

ALB routing: `voice.<domain>` → voice-engine target group (WebSocket, **long deregistration delay**). `api.<domain>` → api. `/internal/*` is denied at the ALB for external traffic. The voice-engine reaches the api through internal service discovery (ECS Service Connect / Cloud Map).

Long calls during deploys: ECS `stopTimeout` maxes out at 120 s, so voice-engine tasks use **ECS task scale-in protection** while they have active sessions. The engine sets protection when its session count is above 0 and clears it when draining completes. Deploys are rolling, with new tasks taking new calls.

## 2. Environments

| Env | Purpose | Shape |
|---|---|---|
| local | Phases 0–9 | Docker Compose + MinIO + cloudflared |
| pilot *(proposed, ADR 0003)* | First real users at low volume | Single EC2 server running Docker Compose, see §5 |
| dev | Optional shared sandbox | Smallest sizes, single-AZ, 1 NAT, may be stopped nightly |
| staging | Pre-prod, real Plivo test numbers | Like prod but single-AZ, small |
| prod | Live | Multi-AZ RDS, 2+ api tasks, autoscaling |

Each environment has its own AWS account (recommended, via Organizations) or at least separate VPC, secrets, and buckets.

## 3. IaC choice

| | **Terraform** | AWS CDK |
|---|---|---|
| Language | HCL | TypeScript/Python |
| Scope | AWS + Cloudflare + Sentry + GitHub providers in one tool | AWS only (others via custom resources) |
| State | S3 + DynamoDB lock (own) | CloudFormation (managed) |
| Plan/diff | `terraform plan`, clear and reviewable | `cdk diff` over CloudFormation, slower rollbacks |
| Hiring/ops familiarity | Very common | Common in AWS-centric teams |
| Risk | State management discipline | CFN stack limits, drift, slower deploys |

**Recommendation: Terraform** (modules + `envs/{dev,staging,prod}`). We also manage Cloudflare (tunnel/DNS) and possibly Sentry, and plans are easier to review before approving changes.

## 4. Cost estimate

### Assumptions
- Avg **3.0 min** per *connected* call. All scenario calls are counted as connected, as a simplification. Unanswered attempts add a small Plivo ring cost, which is ignored here.
- 30 days/month. Calling within a 10-hour daily window. Peak concurrency = 2× the average.
- Agent speaks about 50% of call time at about 900 characters per spoken minute → **about 450 TTS chars per call-minute**.
- STT billed on the full call duration (streaming).
- Realtime LLM: about 10 turns/call, about 3k input + 100 output tokens/turn (with trimming).
- Post-call analysis: about 1 call of 5k input + 800 output tokens.
- FX: ₹88 = $1 (assumption).

### Per-minute variable cost (INR, per connected minute)

| Item | Rate used | ₹/min | Confidence |
|---|---|---|---|
| Plivo outbound India | ₹0.40/min | 0.40 | UNVERIFIED (dev pricing page) |
| STT (Sarvam ~₹0.49/min, Deepgram ~$0.0092 ≈ ₹0.81/min) | ₹0.80 (conservative) | 0.80 | UNVERIFIED |
| TTS (Sarvam Bulbul ₹2.00/1k chars × 450 chars) | — | 0.90 | Vendor pricing page |
| Realtime LLM | placeholder | 0.30 | **UNVERIFIED**, depends on model |
| Analysis LLM (₹0.50/call ÷ 3 min) | placeholder | 0.17 | **UNVERIFIED** |
| **Total variable** | | **≈ ₹2.57/min (≈ $0.029)** | |
| Per 3-min call | | **≈ ₹7.7 (≈ $0.088)** | |

### Monthly totals

| | **Pilot** 100 calls/day | **Growth** 1,000/day | **Scale** 10,000/day |
|---|---|---|---|
| Connected minutes / month | 9,000 | 90,000 | 900,000 |
| Avg / peak concurrency | ~0.5 / 2 | ~5 / 10 | ~50 / 100 |
| Plivo default concurrency (50) and CPS (2) ok? | ✅ | ✅ | ⚠️ Need a limit increase (peak 100 > 50) |
| **Variable (Plivo+STT+TTS+LLM)** | ₹23k (~$263) | ₹231k (~$2.6k) | ₹2.31M (~$26k) |
| ECS Fargate (api, worker, beat, voice-engine) | ~$90 | ~$180 | ~$700 (voice-engine ~8–10 × 1 vCPU) |
| RDS Postgres | ~$30 (t4g.small, single-AZ) | ~$120 (t4g.medium, Multi-AZ) | ~$450 (m7g.large Multi-AZ) |
| ElastiCache Redis | ~$15 | ~$30 | ~$100 |
| ALB | ~$25 | ~$35 | ~$80 |
| NAT gateway (1) + data | ~$45 | ~$60 | ~$200 |
| S3 + CloudFront + CloudWatch + Secrets | ~$15 | ~$50 | ~$250 (recordings at about 0.5 MB/min → ~450 GB/month before retention) |
| **AWS subtotal** | **~$220** | **~$475** | **~$1,780** |
| **Total / month** | **~$480** | **~$3.1k** | **~$28.1k** |
| **Cost per call** | ~$0.16 | ~$0.10 | ~$0.093 |

**Takeaways.** Variable vendor costs dominate above the pilot stage (about 94% at scale). **STT and TTS together are about 66% of variable cost**, so the vendor choice in Phase 0.5 matters more than any AWS sizing decision. At pilot scale, AWS fixed cost dominates. Running staging part-time and a single NAT keeps it low.

### Cost levers
- TTS: cache static utterances (disclosures, fallbacks, common answers); a cheaper voice tier for low-stakes campaigns.
- STT: VAD-gated streaming if the vendor bills by audio sent (verify).
- LLM: small realtime model, strict context trimming, analysis batched off-peak.
- AWS: S3 gateway endpoint (no NAT charges for S3), recording lifecycle to IA/Glacier, Graviton (arm64) images, Fargate Spot for workers.

## 5. Pilot: single server ([ADR 0003](decisions/0003-pilot-single-server.md))

**Status (2026-12-23): chosen and written; nothing exists in AWS yet.** Server and AWS parts: `infra/terraform`. Programs: `infra/prod`. Deploy, rollback, backup, restore: `scripts/prod`. Steps for the owner: [runbooks/deploy.md](runbooks/deploy.md).

For the pilot (about 100 calls/day, peak about 2 concurrent calls), the full Fargate setup's fixed cost (about ₹19k/month) is more than the workload needs. The alternative is one server that runs the **same Docker Compose stack as local**, with only configuration changes.

```mermaid
flowchart LR
  user((Users)) -- HTTPS app. / api. --> CADDY
  plivo((Plivo)) -- HTTPS answer/webhooks --> CADDY
  plivo <-- WSS audio --> CADDY
  subgraph EC2["EC2 t4g.medium · ap-south-1 · Elastic IP"]
    CADDY[Caddy<br/>auto TLS, reverse proxy]
    WEB[web: nginx]
    API[api]
    VE[voice-engine]
    WK[worker + beat]
    PG[(Postgres + pgvector<br/>container, EBS volume)]
    RD[(Redis container)]
    CADDY --> WEB & API & VE
    API & WK --> PG & RD
    VE --> API
  end
  API & WK --> S3D[(S3: recordings, uploads, reports)]
  EC2 -. pg_dump: every 6 h + each deploy .-> S3B[(S3: backups)]
  EC2 -. logs .-> CW[CloudWatch agent]
```

| Component | Choice | Notes |
|---|---|---|
| Server | EC2 **t4g.medium** (2 vCPU, 4 GB, arm64) | Upgrade to t4g.large if the voice engine plus Postgres strain memory. Measure in Phase 0.5 |
| Disk | EBS gp3 40 GB, encrypted | Postgres data volume, plus daily EBS snapshots (Data Lifecycle Manager) |
| Database | Postgres (pgvector image) **in a container** | Nightly `pg_dump` to S3, 14-day retention. RDS replaces it on promotion |
| Redis | Container (AOF on) | ElastiCache replaces it on promotion |
| Object storage | **Real S3** (not MinIO) | Configuration change only (`S3_ENDPOINT_URL` empty, IAM instance role) |
| TLS / routing | **Caddy** (Let's Encrypt): `app.<domain>`, `api.<domain>`, `voice.<domain>` (WebSocket) | Replaces the ALB. `/internal/*` blocked at Caddy |
| Web | nginx container behind Caddy | One place to deploy and roll back. CloudFront can come later |
| Secrets | `/opt/vakta/.env.production` on the server, readable by root only | Locked copy in SSM Parameter Store (`scripts/prod/env-sync.sh`) |
| Access | SSM Session Manager (no SSH port open) | Security group: 80/443 only |
| Logs / alerts | CloudWatch agent; email alarms for server health, CPU, memory, disk > 80%, a missing backup (8 hours without one), and the monthly bill | Sentry for application errors |
| Deploy | GitHub Actions, started by hand → CI → build arm64 images → your approval → ECR → SSM → `scripts/prod/deploy.sh` | Backup, wait for live calls, migrate, start, smoke test; goes back by itself on failure |

### Cost (UNVERIFIED estimates, ₹88 = $1)

| Item | $/month | ₹/month |
|---|---|---|
| EC2 t4g.medium (on-demand) | ~25 | ~2,200 |
| EBS 40 GB + snapshots | ~5 | ~450 |
| Elastic IP (public IPv4) | ~4 | ~330 |
| S3 | ~3 | ~250 |
| CloudWatch + SSM + ECR | ~5 | ~450 |
| **Total** | **~42** | **≈ ₹3,700** |

Compared with full Fargate (≈ ₹19,400) this saves **≈ ₹15,700/month**. A 1-year Savings Plan or reserved instance would lower EC2 by about 30–40%.

### Trade-offs

| | Single server | Fargate (§1) |
|---|---|---|
| Redundancy | None. A server fault stops calls until restore | Multi-task, multi-AZ (prod) |
| Restore time (RTO) | ~30–60 min: new server + newest database copy | Minutes / automatic |
| Data loss window (RPO) | Up to 6 h (a dump every 6 hours) | ~5 min (RDS PITR) |
| Deploys during live calls | Brief drain; calls on the engine must finish first | Rolling with scale-in protection |
| Scale ceiling | About the pilot volume (measure) | Autoscaling |
| Ops effort | Patching the OS, backups are ours | Managed |

### Promotion triggers (move to Fargate when any is true)

- More than about **300 calls/day** or more than **5 peak concurrent calls**, or CPU over 60% sustained.
- A paying customer needs an uptime commitment.
- Data loss of up to 6 hours is no longer acceptable.

**Promotion path** (configuration and IaC only, no app code changes): `pg_dump` → restore into RDS → point `DATABASE_URL` at RDS; Redis → ElastiCache; containers → ECS services; Caddy → ALB; DNS cut-over. Recordings are already in S3.
