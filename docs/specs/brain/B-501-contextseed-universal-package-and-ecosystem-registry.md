---
id: B-501
title: ContextSeed Universal Ecosystem Package, Governed Import/Export, and Local-First Registry
doc_type: contract
status: planned
services:
- brain
- router
- shield
- worker
- forge
- core
- cli
release: '0.14'
depends_on:
- B-202
- B-301
- W-202
- F-201
- P-004
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/sdk/seeds/
- services/brain/src/contextunity/brain/seeds/
- services/shield/src/contextunity/shield/seeds/
- services/router/src/contextunity/router/cortex/seed_loader.py
- services/worker/src/contextunity/worker/jobs/seed_import.py
- packages/cli/src/contextunity/cli/commands/seed.py
- services/brain/tests/test_contextseed_roundtrip.py
- services/worker/tests/test_seed_import_job.py
- packages/cli/tests/test_seed_cli.py
- services/forge/src/contextunity/forge/dashboard/
- services/brain/tests/test_seed_registry.py
- services/forge/tests/test_seed_lineage_view.py
- services/router/tests/test_seed_grants.py
invariants:
- 'INV-SEED-UNIVERSAL-ENVELOPE: ContextSeed (C0 seeds.enabled=false default) uses one signed, versioned, content-addressed envelope with closed SeedSnapshotComponent knowledge, graph, and capability variants over permanent direct ADR-0015 refs, never acting as a full database backup or migration input.'
- 'INV-SEED-IMPORT-GOVERNED-AND-NEUROPATH: Imported knowledge enforces target tombstone anti-resurrection, cross-tenant Shield re-protection, 0.5 confidence cap, Memory Linter, and _audit evidence; executable graph/capability components require explicit Shield-authorized SeedInstallation + SeedGrant and a verified P-004 NeuroPathReceipt chain (S-202 Constitution + W-202 Sandman/TestMan + F-201 review) before seed:* resolution, emitting a P-004 ActivationReceipt.'
- 'INV-REGISTRY-READONLY-RANK: The local-first Ecosystem Registry (registry.enabled=false, registry.publish_external_enabled=false defaults) is a Brain-owned index under brain/seeds/; Forge renders it read-only in Context Lineage and holds no registry store; ranking consumes ContextRank read-only.'
---

# `ContextSeed` Universal Ecosystem Package, Governed Import/Export, and Local-First Registry

## Outcome and Purpose

Deliver the `ContextSeed` universal ecosystem package and local-first `Ecosystem Registry` in `0.14` (`CP-10A` M05–M06, serving as the executable `NeuroPath` activation profile via `seed:*`):

1. Signed, content-addressed `ContextSeed` envelope supporting bounded `SeedSnapshotComponent` knowledge projections, graph definitions, and callable capability exports over permanent direct `ADR-0015` refs.
2. Governed import/export workflow (cross-tenant Shield decrypt/re-protect, target deletion-tombstone anti-resurrection, 0.5 confidence rule, `Memory Linter`, `_audit` findings) on Worker `PATH L`/`PATH T` with a CLI surface.
3. Local-first `Ecosystem Registry` owned by Brain, rendered read-only in Forge Context Lineage, with read-only `ContextRank` quality scoring and default-off external publishing (`registry.publish_external_enabled=false`).
4. `NeuroPath`-verified `SeedInstallation` / `SeedGrant` / `seed:*` activation emitting an `ActivationReceipt` ([P-004](../platform/P-004-neuropath-receipt-and-orchestration-vocabulary.md) types).

Every Brain table added here registers its `ContextSnapshot/v1` disposition in
the [B-301](B-301-context-snapshot-backup-and-restore-proof.md) family registry
inside the task that adds it.

---

## Tasks in this milestone

### task: contextseed-envelope-and-brain-governed-import

```yaml
task_ref: contextseed-envelope-and-brain-governed-import
target: "Implement the signed ContextSeed universal envelope, SeedSnapshotComponent projection, and Brain governed import/export with tombstone anti-resurrection and the 0.5 confidence cap"
contract_revision: 3
depends_on:
  - B-202
  - B-301
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/seeds/
  - services/brain/src/contextunity/brain/seeds/
  - services/brain/tests/test_contextseed_roundtrip.py
status: planned
invariants:
  - "INV-SEED-UNIVERSAL-ENVELOPE"
  - "INV-SEED-IMPORT-GOVERNED-AND-NEUROPATH"
acceptance_criteria:
  - "GIVEN governed Brain knowledge exported to a ContextSeed WHEN imported into a target tenant THEN signature, target deletion-tombstone anti-resurrection, Memory Linter, the 0.5 confidence cap, and _audit evidence are enforced, and new seed tables have ContextSnapshot dispositions."
  - "GIVEN unsigned, tampered, _test-contaminated, or tombstone-resurrecting Seed payloads WHEN imported THEN import fails closed."
subtasks:
  - subtask_ref: contextseed-universal-schema-and-snapshot-component
    title: "Define closed Core ContextSeed envelope and SeedSnapshotComponent projection with knowledge, graph, and capability variants"
  - subtask_ref: brain-governed-seed-import-export
    title: "Implement Brain governed Seed import/export and register seed families in the snapshot registry"
```

### task: seed-reprotection-worker-job-and-cli

```yaml
task_ref: seed-reprotection-worker-job-and-cli
target: "Run Seed import/export as a Worker PATH L/T job with Shield cross-tenant decrypt/re-protect, add Shield SeedInstallation/SeedGrant authorization records, and expose contextunity seed CLI commands"
contract_revision: 1
depends_on:
  - contextseed-envelope-and-brain-governed-import
tags: [default]
scope:
  - services/shield/src/contextunity/shield/seeds/
  - services/worker/src/contextunity/worker/jobs/seed_import.py
  - packages/cli/src/contextunity/cli/commands/seed.py
  - services/worker/tests/test_seed_import_job.py
  - packages/cli/tests/test_seed_cli.py
status: planned
invariants:
  - "INV-SEED-IMPORT-GOVERNED-AND-NEUROPATH"
acceptance_criteria:
  - "GIVEN a cross-tenant Seed import on PATH L or PATH T WHEN the Worker job runs THEN Shield decrypts and re-protects every ADR-0015 ref for the target tenant and a plaintext-external payload fails closed."
  - "GIVEN an admin installing a Seed WHEN Shield records SeedInstallation and SeedGrant THEN each record is scoped to tenant and project with a SecurityAuditRecord, and a project credential cannot grant another tenant."
subtasks:
  - subtask_ref: shield-seed-reprotection
    title: "Add Shield cross-tenant decrypt/re-protect for Seed refs"
  - subtask_ref: worker-seed-job-and-cli
    title: "Add the Worker PATH L/T Seed job and contextunity seed CLI"
```

### task: brain-ecosystem-registry-and-lineage-view

```yaml
task_ref: brain-ecosystem-registry-and-lineage-view
target: "Deliver the Brain-owned local-first Ecosystem Registry with read-only ContextRank scoring and a read-only Forge Context Lineage membership view"
contract_revision: 1
depends_on:
  - contextseed-envelope-and-brain-governed-import
  - F-201
tags: [default]
scope:
  - services/brain/src/contextunity/brain/seeds/registry.py
  - services/forge/src/contextunity/forge/dashboard/
  - services/brain/tests/test_seed_registry.py
  - services/forge/tests/test_seed_lineage_view.py
status: planned
invariants:
  - "INV-REGISTRY-READONLY-RANK"
acceptance_criteria:
  - "GIVEN signed ContextSeeds published to the local-first Ecosystem Registry WHEN queried via CLI or Forge THEN provenance, signed Context Lineage package membership, and read-only ContextRank scoring render, external publication stays default-off, and Forge holds no registry table."
subtasks:
  - subtask_ref: brain-registry-index
    title: "Implement the Brain registry index with ContextRank read-only scoring"
  - subtask_ref: forge-lineage-membership-view
    title: "Render registry membership read-only in Forge Context Lineage"
```

### task: seed-neuropath-installation-and-grant-resolution

```yaml
task_ref: seed-neuropath-installation-and-grant-resolution
target: "Implement NeuroPath-verified SeedInstallation, SeedGrant, ActivationReceipt, and fail-closed seed:* Router resolution"
contract_revision: 3
depends_on:
  - seed-reprotection-worker-job-and-cli
  - W-202
  - P-004:neuropath-and-orchestration-contract-models
tags: [default]
scope:
  - services/router/src/contextunity/router/cortex/seed_loader.py
  - services/router/tests/test_seed_grants.py
status: planned
invariants:
  - "INV-SEED-IMPORT-GOVERNED-AND-NEUROPATH"
acceptance_criteria:
  - "GIVEN a Seed exporting a graph or capability component WHEN installed and resolved via seed:* THEN Router verifies the complete P-004 NeuroPathReceipt chain (S-202 Constitution, W-202 Sandman/TestMan, F-201 review) plus explicit Shield SeedInstallation and SeedGrant before activation and emits an ActivationReceipt; a missing or out-of-order checkpoint fails closed."
subtasks:
  - subtask_ref: seed-installation-grant-and-activation
    title: "Implement SeedInstallation/SeedGrant verification, ActivationReceipt emission, and fail-closed seed:* resolution"
```
