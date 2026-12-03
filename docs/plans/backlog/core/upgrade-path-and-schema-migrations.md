---
id: BKL-CORE-010
title: "Platform upgrade path: rolling lockstep upgrades and forward-only schema migrations for every service store"
doc_type: backlog
status: planned
services:
  - core
  - brain
  - shield
  - worker
  - router
kind: question
priority: high
problem: "Only Brain has a migration and snapshot story (B-301, B-502). Shield vault/PKI tables, Worker WorkflowRunRecord stores, and Router Redis registrations have no owned upgrade path, so an operator cannot move a running deployment from one lockstep release to the next with a tested procedure or rollback point."
trigger: "Before the first deployment that must upgrade in place across a release boundary (expected after W-001 and S-001 put durable state in Worker and Shield in 0.7)."
depends_on:
  - W-001
  - S-001
  - B-301
owners:
  - docs/development/upgrade.md
---

# Platform upgrade path

Open questions to answer before a milestone is cut:

- Which stores need versioned, forward-only migrations (Shield SQLite/PostgreSQL,
  Worker run records, Router Redis registration keys) and who runs them.
- Whether services may run mixed versions during a rolling upgrade, given
  lockstep versioning, or whether upgrades are stop-the-world per deployment.
- The pre-upgrade backup point for each store (Brain uses `ContextSnapshot/v1`;
  Shield and Worker have none, see `BKL-SHIELD-006`).
- A tested downgrade or restore procedure per release.
