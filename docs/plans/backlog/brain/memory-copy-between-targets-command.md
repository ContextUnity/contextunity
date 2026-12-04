---
id: BKL-BRAIN-010
title: "Convenience Command to Copy Brain Memory From One Target to Another"
doc_type: backlog
status: planned
services:
  - brain
  - cli
kind: idea
priority: low
problem: "Moving memory built in a local Brain into a remote Brain works through the existing Brain API with a token that may write to the destination tenant, but an operator has to script the read and the write by hand."
trigger: "After P-103 and P-104 land, if operators who run a local Brain beside a remote Router ask for a single command."
depends_on:
  - P-103
  - P-104
---

# Convenience Command to Copy Brain Memory From One Target to Another

## Idea Summary

[ADR-0024](../../../adr/0024-single-platform-command-targets-and-run-modes.md)
lets an operator run a local Brain beside a remote Router. The remote Router
keeps using its own Brain, so local work reaches it only when the operator
copies it. That is possible today with the existing Brain read and write RPCs
and a token that carries `brain:write` for the destination tenant.

A single command (for example `contextunity memory push --from local --to
staging`) would wrap that read and write, with an explicit tenant mapping, a
preview of what would be written, and safe repetition.

## Boundaries

- It uses the public Brain API and existing tokens only; it adds no new token
  type and no storage-level copy.
- It does not duplicate
  [B-301](../../../milestones/B-301-context-snapshot-backup-and-restore-proof.md)
  (backup and restore),
  [B-502](../../../milestones/B-502-brain-sqlite-postgres-migration-and-schema-retirement.md)
  (SQLite and PostgreSQL migration), or
  [B-501](../../../milestones/B-501-contextseed-universal-package-and-ecosystem-registry.md)
  (shareable packages).
