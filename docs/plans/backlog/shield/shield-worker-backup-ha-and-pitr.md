---
id: BKL-SHIELD-006
title: "Shield vault and Worker run-record backup, high availability, and point-in-time recovery"
doc_type: backlog
status: planned
services:
  - shield
  - worker
  - core
kind: deferred
priority: high
problem: "B-301 backs up Brain only and S-002 proves Shield authority recovery watermarks, but no milestone backs up ShieldVault secrets, PKI and grant tables, or Worker WorkflowRunRecords, and no store has a high-availability or point-in-time-recovery design. Losing the Shield database loses every project secret and signing key."
trigger: "Before PgSecretStore (S-001, 0.7) holds production secrets, and before Worker durable run records (W-001, 0.7) back long-running workflows."
depends_on:
  - S-001
  - S-002
  - W-001
  - B-301
owners:
  - docs/runbooks/shield-worker-backup.md
---

# Shield and Worker backup, HA, and PITR

Deferred design work:

- Encrypted Shield backups that preserve S-002 monotonic epoch, grant, and
  revocation watermarks, with a restore drill.
- Worker run-record backup consistent with Temporal history on PATH T and the
  Huey store on PATH L.
- PostgreSQL HA and PITR for Brain, Shield, and Worker databases (relates to
  `BKL-CORE-003`).
- Recovery time and recovery point objectives per store, measured like B-301.
