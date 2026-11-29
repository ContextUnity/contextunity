---
id: B-501
title: "ContextSeed Universal Ecosystem Package, Governed Import/Export, and Local-First Registry"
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
release: "0.14"
owners:
  - packages/core/src/contextunity/core/sdk/seeds/
  - services/brain/src/contextunity/brain/seeds/
  - services/router/src/contextunity/router/cortex/seed_loader.py
  - services/worker/src/contextunity/worker/jobs/seed_import.py
  - services/forge/src/contextunity/forge/registry/
  - packages/cli/src/contextunity/cli/commands/seed.py
depends_on:
  - B-202
  - B-301
  - W-202
invariants:
  - "INV-SEED-UNIVERSAL-ENVELOPE: ContextSeed (C0 seeds.enabled=false default) uses one signed, versioned, content-addressed envelope with closed SeedSnapshotComponent knowledge, graph, and capability variants over permanent direct ADR-0015 refs, never acting as a full database backup or migration input."
  - "INV-SEED-IMPORT-GOVERNED-AND-NEUROPATH: Imported knowledge enforces target tombstone anti-resurrection, cross-tenant Shield re-protection, 0.5 confidence cap, Memory Linter, and _audit evidence; executable graph/capability components require explicit Shield-authorized SeedInstallation + SeedGrant and verified NeuroPath (S-202 Constitution + W-202 Sandman/TestMan + F-201 review) before seed:* resolution."
  - "INV-REGISTRY-READONLY-RANK: Local-first Ecosystem Registry (registry.enabled=false, registry.publish_external_enabled=false defaults) indexes signed provenance-carrying packages, exposes signed membership for Forge Context Lineage, and consumes ContextRank read-only."
---

# `ContextSeed` Universal Ecosystem Package, Governed Import/Export, and Local-First Registry

## Outcome and Purpose

Deliver the `ContextSeed` universal ecosystem package and local-first `Ecosystem Registry` in `0.14` (`CP-10A` M05–M06, serving as the executable `NeuroPath` activation profile via `seed:*`):

1. Signed, content-addressed `ContextSeed` envelope supporting bounded `SeedSnapshotComponent` knowledge projections, graph definitions, and callable capability exports over permanent direct `ADR-0015` refs.
2. Governed import/export workflow (cross-tenant Shield decrypt/re-protect, target deletion-tombstone anti-resurrection, 0.5 confidence rule, `Memory Linter`, `_audit` findings, signed membership composed in Forge Context Lineage) plus `NeuroPath`-verified `SeedInstallation` / `SeedGrant` / `seed:*` activation.
3. Local-first `Ecosystem Registry` with signed indexing, read-only `ContextRank` quality scoring, and default-off external publishing (`registry.publish_external_enabled=false`).

---

## Tasks in this milestone

### task: contextseed-envelope-and-governed-knowledge-roundtrip

```yaml
task_ref: contextseed-envelope-and-governed-knowledge-roundtrip
target: "Implement signed ContextSeed universal envelope, SeedSnapshotComponent projection, cross-tenant ADR-0015 re-protection, tombstone anti-resurrection, and 0.5-capped governed import/export"
contract_revision: 2
depends_on:
  - B-202
  - B-301
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/seeds/
  - services/brain/src/contextunity/brain/seeds/
  - services/shield/src/contextunity/shield/seeds/
  - services/worker/src/contextunity/worker/jobs/seed_import.py
  - packages/cli/src/contextunity/cli/commands/seed.py
  - services/brain/tests/test_contextseed_roundtrip.py
  - services/worker/tests/test_seed_import_job.py
status: planned
invariants:
  - "INV-SEED-UNIVERSAL-ENVELOPE"
  - "INV-SEED-IMPORT-GOVERNED-AND-NEUROPATH"
acceptance_criteria:
  - "GIVEN governed Brain knowledge exported to a ContextSeed WHEN imported into a target tenant on PATH L/T THEN grants, signature, cross-tenant Shield re-protection, target deletion-tombstone anti-resurrection, Memory Linter, 0.5 confidence cap, and _audit evidence are enforced end-to-end."
  - "GIVEN unsigned, tampered, _test-contaminated, tombstone-resurrecting, or plaintext-external Seed payloads WHEN imported THEN import fails closed."
subtasks:
  - subtask_ref: contextseed-universal-schema-and-snapshot-component
    title: "Define closed Core ContextSeed envelope and SeedSnapshotComponent projection with knowledge, graph, and capability variants"
  - subtask_ref: seed-knowledge-import-export-workflow
    title: "Implement Worker PATH L/T + Shield re-protection + Brain governed Seed import/export and CLI commands"
```

### task: seed-neuropath-grants-lineage-and-local-registry

```yaml
task_ref: seed-neuropath-grants-lineage-and-local-registry
target: "Deliver local-first Ecosystem Registry, Forge Context Lineage Seed membership, and NeuroPath-verified SeedInstallation/SeedGrant/seed:* resolution"
contract_revision: 2
depends_on:
  - contextseed-envelope-and-governed-knowledge-roundtrip
  - W-202
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/seeds/
  - services/router/src/contextunity/router/cortex/seed_loader.py
  - services/shield/src/contextunity/shield/seeds/
  - services/forge/src/contextunity/forge/registry/
  - packages/cli/src/contextunity/cli/commands/seed.py
  - services/router/tests/test_seed_grants.py
  - packages/cli/tests/test_seed_cli.py
status: planned
invariants:
  - "INV-SEED-IMPORT-GOVERNED-AND-NEUROPATH"
  - "INV-REGISTRY-READONLY-RANK"
acceptance_criteria:
  - "GIVEN signed ContextSeeds published to the local-first Ecosystem Registry WHEN queried via CLI or Forge THEN provenance, signed Context Lineage package membership, and read-only ContextRank scoring render cleanly while external publication stays default-off."
  - "GIVEN a Seed exporting a graph or capability component WHEN installed and resolved via seed:* THEN Router and Shield verify complete NeuroPath receipts (S-202 Constitution, W-202 Sandman/TestMan, F-201 review) plus explicit SeedInstallation and SeedGrant before activation, emitting an ActivationReceipt."
subtasks:
  - subtask_ref: local-ecosystem-registry-and-lineage-view
    title: "Implement local-first Ecosystem Registry, read-only ContextRank scoring, Forge Context Lineage membership, and CLI surface"
  - subtask_ref: seed-neuropath-installation-and-grant-resolution
    title: "Implement NeuroPath-verified SeedInstallation, SeedGrant, ActivationReceipt, and fail-closed seed:* Router resolution"
```
