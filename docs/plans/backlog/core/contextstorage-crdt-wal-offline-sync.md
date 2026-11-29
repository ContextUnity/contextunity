---
id: BKL-CORE-009
title: "ContextStorage: WAL, CRDT Differential Sync, Gossip, and Offline Worker Buffer"
doc_type: backlog
status: planned
services:
  - core
  - brain
  - worker
  - shield
kind: idea
priority: medium
problem: "Edge and multi-node ContextUnity installations need conflict-free differential state replication and offline-resilient write buffering across intermittently connected nodes without losing tombstone anti-resurrection or tenant/project isolation."
trigger: "After B-301 ContextSnapshot/v1, B-502 SQLite<->PostgreSQL migration, and BKL-EXT-004 P2P Mesh are operational."
depends_on:
  - B-301
  - B-502
owners:
  - services/brain/src/contextunity/brain/backup/
  - services/worker/src/contextunity/worker/
---

# `ContextStorage`: WAL, CRDT Differential Sync, Gossip, and Offline Worker Buffer

## Summary

Deliver the Post-1.0 distributed storage replication layer referenced in the Evolutionary Horizon:

- **Differential WAL / Snapshot Sync**: Exchange delta segments built on `ContextSnapshot/v1` and `ADR-0015` encrypted external objects rather than full-database copies.
- **Conflict-Free Merging (CRDT)**: Deterministic state-based or op-based merge rules for `BrainCell`, `CellEdges`, `BrainSynapse`, and tombstones (tombstones always dominate to preserve anti-resurrection invariants).
- **Offline Worker Buffer**: Durable local queue allowing edge nodes to continue recording work while disconnected and reconcile idempotently on reconnect with explicit `ADR-0008` recovery/sync provenance.
- **Gossip Discovery**: Peer state-vector exchange layered over `BKL-EXT-004` authenticated P2P transport without exposing unencrypted tenant payloads.
