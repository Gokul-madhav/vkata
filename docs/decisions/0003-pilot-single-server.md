# 0003 — Single-server pilot deployment

Status: **Accepted 2026-12-23 (option A)** under the owner's go-ahead for Phase 10. Nothing is created on AWS until the owner opens the account and accepts the monthly cost. · Date: 2026-11-25
Changes a fixed decision: master prompt §2 "Infra: AWS ECS Fargate…" (for the **pilot only**).

> ADR numbers 0001 (voice vendors) and 0002 (Plivo) are reserved for Phases 0.5 and 5.

## Context

At pilot volume (about 100 calls/day, peak about 2 concurrent calls), the full Fargate topology costs about ₹19,400/month in AWS fixed costs (aws.md §4), and most of it is idle capacity: NAT gateway, ALB, multiple tasks, managed data stores. The application is already built to run as one Docker Compose stack locally.

## Decision

Run the pilot on **one EC2 t4g.medium in ap-south-1** with the same Docker Compose stack, Caddy for TLS, and real S3 for objects. The web app is served by nginx behind Caddy on the same server (not CloudFront). Details are in [aws.md §5](../aws.md#5-pilot-option-single-server-proposed-see-adr-0003). Move to the Fargate topology when a promotion trigger is hit.

## Options considered

| Option | ≈ ₹/month | Pros | Cons |
|---|---|---|---|
| **A. Single EC2 + Compose (recommended)** | ~3,700 | Cheapest; same stack as local; simple to debug | No redundancy; we patch the OS and run backups |
| B. Lean Fargate (1 api, merged worker on Spot, smallest RDS/Redis, no NAT) | ~10,000–12,000 | Managed data stores; closer to the final architecture | 3× the cost of A for pilot volume |
| C. Full Fargate (aws.md §1) | ~19,400 | Production-grade from day one | Mostly idle capacity at pilot volume |

## Consequences

- **No application code differences.** Every difference is environment configuration (`DATABASE_URL`, `REDIS_URL`, `S3_*`, `PUBLIC_*_URL`). The local release gate also proves the pilot.
- The server is in **ap-south-1**, so media anchoring and latency assumptions are unchanged.
- The Terraform tool choice (Phase 0 D8) still applies. The pilot module is small (VPC, EC2, EIP, S3, CloudFront, IAM role, SSM, DLM).
- Risks to accept: up to 6 h data loss (a dump every 6 hours since 24 Dec 2026; WAL archiving would reduce it further), and downtime during server faults. Not acceptable for customers who need an uptime commitment.
- Promotion triggers and path: aws.md §5.

## Needs from you

Approve A, choose B or C instead, or defer the decision to Phase 10.
