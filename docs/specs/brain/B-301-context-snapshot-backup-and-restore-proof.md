---
id: B-301
title: ContextSnapshot/v1 Foundation, Encrypted Backup Stores, and Isolated Restore Proof
doc_type: contract
status: planned
services:
- brain
- worker
- core
release: '0.13'
depends_on:
- S-101
- W-101
- B-201
- B-202
- B-401
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/sdk/snapshot.py
- services/brain/src/contextunity/brain/backup/
- services/worker/src/contextunity/worker/jobs/backup_restore.py
- services/brain/tests/test_context_snapshot_v1.py
- services/brain/tests/test_backup_restore_drill.py
- services/worker/tests/test_backup_restore_job.py
invariants:
- 'INV-SNAPSHOT-FAMILY-REGISTRY-OWNED: The ContextSnapshot/v1 family-disposition registry is the single list of persisted Brain families; any later milestone that adds a Brain table registers its disposition in the same task that adds the table, so a snapshot never meets UNCLASSIFIED_DOMAIN in a released build.'
- 'INV-SNAPSHOT-V1-SEALED: ContextSnapshot/v1 produces a complete signed logical-family manifest (including zero-count entries and explicit authoritative | derived_regenerate | external_reference | ephemeral_excluded dispositions; unknown family is UNCLASSIFIED_DOMAIN) and canonical chunks with verified digests.'
- 'INV-BACKUP-ADR0015-CIPHERTEXT: External S3/R2/MinIO backup payloads (brain.yml backup.store.kind=encrypted_object_store) are S-101 envelope-encrypted ciphertext only with signed metadata manifests; plaintext is permitted solely under explicit backup.store.kind=trusted_filesystem and never as fallback.'
- 'INV-RESTORE-ANTI-RESURRECTION: Isolated restore verifies manifest signatures, reconciles against current B-201 governance/tombstone/revocation authority so deleted or purged sources never resurrect, and aborts fail-closed on >50% anomalous drop safeguards.'
---

# `ContextSnapshot/v1` Foundation, Encrypted Backup Stores, and Isolated Restore Proof

## Outcome and Purpose

Deliver the `CP-9R` backup & recovery substrate in `0.13` (`brain.yml: backup.enabled=false`, `backup.restore_drill_enabled=false`, `backup.strategy.kind=baseline`, `backup.store.kind=trusted_filesystem|encrypted_object_store`): canonical `ContextSnapshot/v1` builder/verifier across all governed Brain families (`B-201`), trusted-local and `ADR-0015` encrypted-external backup stores over `WorkerStrongman` (`W-101` `PATH L`/`PATH T`), isolated restore drill with tombstone anti-resurrection and 50% drop safeguards, and measured RTO/RPO receipts — forming the sealed input contract for `S-302`, `B-501`, and `B-502`.

Ordering: this milestone follows [B-202](B-202-contextrank-procedures-eval-governance-and-cli.md)
and [B-401](B-401-engram-path-scope-rls-isolation.md) in `0.13`, so the first
family registry covers every Brain table through `0.13` (governance, threads,
ContextRank, procedures, evaluation refs) and the snapshot reader runs under
the final path-scope RLS model. `0.14` milestones that add Brain tables
([S-302](../shield/S-302-tenant-erasure-authority.md) retirement records,
[B-501](B-501-contextseed-universal-package-and-ecosystem-registry.md) seeds and
registry) register their dispositions in their own tasks.

Scope: this milestone backs up Brain only. Shield authority recovery is proven
by [S-002](../shield/S-002-signer-cross-tenant-policy-and-recovery.md); Shield vault and
Worker run-record backup, HA, and PITR are tracked in `BKL-SHIELD-006`.

---

## Tasks in this milestone

### task: context-snapshot-v1-builder-and-verifier

```yaml
task_ref: context-snapshot-v1-builder-and-verifier
target: "Implement canonical ContextSnapshot/v1 complete family-disposition registry, chunk serializer, signed manifest, and strict integrity verifier"
contract_revision: 3
depends_on:
  - B-201
  - B-202
  - B-401
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/snapshot.py
  - services/brain/src/contextunity/brain/backup/
  - services/brain/tests/test_context_snapshot_v1.py
status: planned
invariants:
  - "INV-SNAPSHOT-V1-SEALED"
  - "INV-SNAPSHOT-FAMILY-REGISTRY-OWNED"
acceptance_criteria:
  - "GIVEN the Brain schema catalog on SQLite and PostgreSQL WHEN a contract test compares it with the family registry THEN every table has exactly one disposition, so a table added without registration fails CI before release."
  - "GIVEN a SQLite or PostgreSQL Brain database WHEN ContextSnapshot/v1 builds and seals a snapshot THEN every persisted family (including B-201 governance/threads/tombstones) registers an explicit disposition, serializes canonical chunks, and signs a Shield manifest; any unclassified family fails closed with UNCLASSIFIED_DOMAIN."
  - "GIVEN a tampered chunk, missing family disposition, or invalid signature WHEN verified THEN verification fails closed."
subtasks:
  - subtask_ref: snapshot-v1-manifest-and-chunks
    title: "Define closed ContextSnapshot/v1 manifest/disposition/chunk contracts and backend-consistent SQLite/PostgreSQL source reader"
  - subtask_ref: snapshot-v1-signature-verifier
    title: "Implement deterministic digest, schema-fingerprint, and Shield signature verification over snapshot chunks"
```

### task: encrypted-backup-stores-and-isolated-restore-proof

```yaml
task_ref: encrypted-backup-stores-and-isolated-restore-proof
target: "Wire TrustedLocal and S-101 ADR-0015 encrypted-external backup stores with Worker PATH L/T restore drills, B-201 anti-resurrection, and 50% drop safeguard"
contract_revision: 2
depends_on:
  - context-snapshot-v1-builder-and-verifier
  - S-101
  - W-101
tags: [default]
scope:
  - services/brain/src/contextunity/brain/backup/
  - services/worker/src/contextunity/worker/jobs/backup_restore.py
  - services/brain/tests/test_backup_restore_drill.py
  - services/worker/tests/test_backup_restore_job.py
status: planned
invariants:
  - "INV-BACKUP-ADR0015-CIPHERTEXT"
  - "INV-RESTORE-ANTI-RESURRECTION"
acceptance_criteria:
  - "GIVEN BackupService executing through Worker PATH L/T with backup.store.kind=encrypted_object_store WHEN writing to S3/MinIO THEN ciphertext-only bytes and signed S-101 receipts are stored after Effect Authorization."
  - "GIVEN an isolated restore drill WHEN restoring into a clean namespace THEN canonical digest parity, anti-resurrection against newer B-201 deletion/purge tombstones and Shield revocations, 50% drop guard, and RTO/RPO metrics pass; plaintext downgrade fails closed."
subtasks:
  - subtask_ref: dual-backup-stores-and-worker-jobs
    title: "Implement trusted_filesystem and encrypted_object_store BackupStrategy adapters over Worker PATH L/T"
  - subtask_ref: restore-drill-anti-resurrection-proof
    title: "Prove isolated restore, B-201 tombstone anti-resurrection, 50% drop safeguard, and RTO/RPO measurement"
```
