---
id: BKL-CORE-003
title: "Production PostgreSQL hardening, PITR, and self-hosted Garage S3 storage"
doc_type: backlog
status: planned
services:
  - core
  - brain
  - shield
kind: deferred
priority: medium
problem: "Production multi-tenant deployments need reproducible PostgreSQL tuning/WAL archiving/PITR (pgbackrest) and an optional self-hosted S3-compatible object storage profile (Garage) for ADR-0015 encrypted offload and backups."
trigger: "Promote when deploying ContextUnity to a production or staging multi-tenant cluster beyond single-host Docker Compose."
depends_on:
  - S-101
  - B-301
owners:
  - infrastructure/
  - services/brain/
  - services/shield/
---

# Production PostgreSQL hardening, PITR, and self-hosted Garage S3 storage

## 1. PostgreSQL production hardening & disaster recovery

- Production `cu-data` tuning profile (shared_buffers, work_mem, maintenance_work_mem, autovacuum for high-churn `execution_traces` and `cells`/`pgvector` tables).
- Continuous WAL archiving and Point-in-Time Recovery (PITR) via `pgbackrest` with automated restore-verification drills.
- Separation of physical DB disaster recovery from Brain-owned logical `ContextSnapshot/v1` tenant backup/restore (ADR-0008).

## 2. Self-hosted Garage S3 cluster (optional on-prem object store)

- Self-hosted S3-compatible Garage cluster as an on-premise alternative to cloud S3 / Cloudflare R2 for ADR-0015 encrypted external offload and snapshots.
- Strictly stores immutable Shield-encrypted ciphertext only; uses the exact same Worker object-store contract as S3/R2 without vendor-specific bypasses.
