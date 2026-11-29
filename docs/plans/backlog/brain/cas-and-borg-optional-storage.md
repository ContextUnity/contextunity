---
id: BKL-BRAIN-001
title: "Optional Storage Optimization: CAS Bindings, Safe CAS GC, and Borg Backup Strategy (P10-I)"
doc_type: backlog
status: planned
services:
  - brain
  - worker
  - shield
  - core
kind: deferred
priority: medium
problem: "Direct ADR-0015 external refs and Phase 9 ContextSnapshot backups work without deduplicating repeated large artifacts across backups/seeds/datasets; optional Content-Addressable Storage (CAS) + GC and Borg backup dedup reduce storage footprint at scale."
trigger: "Promote when external object storage volume or snapshot frequency justifies CAS dedup/GC or Borg backup strategy on top of permanent direct ADR-0015 refs."
depends_on:
  - B-301
  - B-501
---

# Optional Storage Optimization: CAS Bindings, Safe CAS GC, and Borg Backup Strategy (`P10-I`)

## Consolidated Scope (formerly Phase 10 M03, M04, M08)

1. **CAS Core Client & Tenant-Safe Bindings**: opaque tenant-bound content-addressed wrapper over permanent direct ADR-0015 refs (never replacing direct refs, never introducing a new encryption envelope, never exposing cross-tenant content hashes).
2. **CAS Reference Registry & Safe GC**: every enabled CAS producer registers typed live reference snapshots and tenant inventory/hold receipts before GC can reclaim unreferenced blobs; uncertainty fails closed.
3. **Borg `BackupStrategy` Adapter**: optional deduplicated point-in-time backup transform composing with `B-301` stores while keeping direct baseline create/verify/restore permanently supported.
