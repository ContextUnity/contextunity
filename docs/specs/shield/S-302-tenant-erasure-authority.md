---
id: S-302
title: Verified Tenant Retirement, Legal-Hold Retention, Multi-Owner Erasure Receipts, and Retire CLI
doc_type: contract
status: planned
services:
- shield
- brain
- worker
- router
- cli
- core
- sdk
release: '0.14'
depends_on:
- S-301
- S-101
- B-201
- B-301
- P-205
- S-002
guidance:
  hitl: pro
owners:
- packages/core/protos/shield.proto
- packages/core/protos/brain.proto
- packages/sdk/src/contextunity/sdk/clients/brain/
- services/shield/src/contextunity/shield/db/
- services/shield/src/contextunity/shield/secrets/
- services/shield/src/contextunity/shield/service/
- services/brain/src/contextunity/brain/retirement/
- services/worker/src/contextunity/worker/tenant_lifecycle/
- services/router/src/contextunity/router/service/tenant_cleanup.py
- packages/cli/src/contextunity/cli/commands/tenant.py
- packages/core/src/contextunity/core/sdk/tenant_retirement.py
- services/shield/tests/test_tenant_legal_holds.py
- services/shield/tests/test_tenant_retirement_proof.py
- services/brain/tests/test_tenant_retirement.py
- services/worker/tests/test_tenant_retirement.py
- packages/cli/tests/test_tenant_retire_cli.py
invariants:
- 'INV-RETIREMENT-HOLD-AND-PONR: Active legal/retention holds transition a retiring tenant to an explicit held (retained-under-hold) state keeping access revoked and emitting zero TenantErasureIntent; cancelling retirement before the point of no return restores suspended (never active).'
- 'INV-NO-GENERIC-KEY-DESTRUCTION-RPC: Shield introduces no generic DeleteTenant or epoch key-destruction RPC; Shield purges tenant-scoped ShieldVault secrets under TenantErasureIntent and commits final retired status with a signed TenantRetirementProof + metadata-only audit tombstone only after complete owner receipts verify.'
- 'INV-BRAIN-ERASURE-INTENT-AND-HOLD: Under an active hold, Brain records retained tenant resource refs with zero deletions; destructive Brain purge executes only after verifying suspended status, B-301 backup/restore proof, zero active holds, and a fresh TenantErasureIntent EffectAuthorizationDecision.'
- 'INV-BRAIN-ERASURE-RECEIPT-COMPLETENESS: Brain reuses canonical source deletion/purge tombstones and emits a signed owner erasure receipt only after purging all tenant families (blackboard, cells, cell_edges, synapses, engrams, traces, conversation_records, UDB, problem_threads) and proving zero residual reads.'
- 'INV-ERASURE-COMPLETE-OWNER-INVENTORY: Tenant retirement inventories every active tenant resource owner (Brain, ShieldVault secrets, Worker WorkflowRunRecords/artifacts, Router tenant bindings/caches, and ADR-0015 external objects); any unknown or unverified owner blocks finalization fail-closed.'
- 'INV-ERASURE-PONR-AND-HELD-ORDER: Retirement executes BeginTenantTransition(retiring) -> drain + owner inventory -> ContextSnapshot backup & restore proof -> hold check (held commits retained-under-hold and stops; pre-PONR cancel restores suspended) -> TenantErasureIntent + fresh EffectAuthorizationDecision -> dependency-ordered owner erasure receipts -> Shield CommitTenantTransition(retired) + TenantRetirementProof.'
---

# Verified Tenant Retirement, Legal-Hold Retention, Multi-Owner Erasure Receipts, and Retire CLI

## Outcome and Purpose

Deliver end-to-end verified tenant retirement (`P9-L`) in `0.14` across Shield, Brain, Worker, Router, and CLI: `BeginTenantTransition(retiring)`, legal/retention-hold evaluation committing explicit `held` (`retained-under-hold`) state without destructive erasure, pre-PONR cancel-to-`suspended` semantics, `TenantErasureIntent` -> `EffectAuthorizationDecision` gating, Brain full-family inventory/tombstone-preserving purge + signed owner erasure receipts, ShieldVault tenant-secret purge receipt, Worker multi-owner orchestration + `contextunity tenant retire` CLI, and `CommitTenantTransition(retired, proof_digest)` producing a signed `TenantRetirementProof` and metadata-only audit tombstone (with zero generic `DeleteTenant` or epoch key-destruction RPC).

`retiring`, `held`, and `retired` are members of the closed tenant state enum
that [S-301](S-301-tenant-lifecycle-authority.md) reserves; this milestone is
the only one that admits transitions into them. Retirement commands require the
platform-admin principal defined by [S-002](S-002-signer-cross-tenant-policy-and-recovery.md).
Brain retirement records added under `brain/retirement/` register their
`ContextSnapshot/v1` disposition in the [B-301](../brain/B-301-context-snapshot-backup-and-restore-proof.md)
family registry in the Brain task that adds them.

---

## Tasks in this milestone

### task: tenant-legal-holds-and-erasure-intent

```yaml
task_ref: tenant-legal-holds-and-erasure-intent
target: "Implement Shield retiring/held lifecycle transitions, pre-PONR cancel-to-suspended rule, and TenantErasureIntent EffectAuthorization gating"
contract_revision: 2
depends_on:
  - S-301
  - S-101
  - B-201
tags: [default]
scope:
  - packages/core/protos/shield.proto
  - packages/core/src/contextunity/core/sdk/tenant_retirement.py
  - services/shield/src/contextunity/shield/db/tenant_retirement.py
  - services/shield/src/contextunity/shield/service/handlers/tenant_retirement.py
  - services/shield/tests/test_tenant_legal_holds.py
status: planned
invariants:
  - "INV-RETIREMENT-HOLD-AND-PONR"
acceptance_criteria:
  - "GIVEN a suspended tenant with an active legal/retention hold WHEN retirement is evaluated THEN Shield commits held state keeping access revoked, records retained owner refs, and issues zero TenantErasureIntent."
  - "GIVEN a retiring tenant cancelled before the point of no return WHEN cancelled THEN Shield restores tenant state to suspended (never active); non-suspended tenants reject retirement fail-closed."
  - "GIVEN a suspended tenant with backup/restore proof and zero holds WHEN TenantErasureIntent is submitted by verified admin authority THEN Shield issues a fresh bound EffectAuthorizationDecision and SecurityAuditRecord."
subtasks:
  - subtask_ref: legal-hold-held-state-and-erasure-intent
    title: "Implement BeginTenantTransition(retiring), held transition, pre-PONR cancel->suspended, and TenantErasureIntent evaluation"
  - subtask_ref: legal-hold-and-ponr-tests
    title: "Add tests proving held retention without erasure, pre-PONR cancel->suspended, and non-suspended rejection"
```

### task: shield-secret-purge-and-retirement-proof

```yaml
task_ref: shield-secret-purge-and-retirement-proof
target: "Implement ShieldVault tenant-secret purge receipt and CommitTenantTransition(retired) issuing signed TenantRetirementProof + audit tombstone without epoch key destruction"
contract_revision: 2
depends_on:
  - tenant-legal-holds-and-erasure-intent
tags: [default]
scope:
  - services/shield/src/contextunity/shield/secrets/tenant_purge.py
  - services/shield/src/contextunity/shield/service/handlers/tenant_retirement.py
  - services/shield/tests/test_tenant_retirement_proof.py
status: planned
invariants:
  - "INV-NO-GENERIC-KEY-DESTRUCTION-RPC"
acceptance_criteria:
  - "GIVEN incomplete, unknown-owner, or mismatched owner erasure receipts WHEN CommitTenantTransition(retired) is called THEN Shield rejects fail-closed and preserves retiring state."
  - "GIVEN verified complete owner receipts (including ShieldVault tenant-secret purge receipt) WHEN finalizing retirement THEN Shield commits permanent retired status, writes a metadata-only audit tombstone, and emits a signed TenantRetirementProof while preserving epoch verification keys for historical audit/held proofs."
subtasks:
  - subtask_ref: shieldvault-tenant-secret-purge-and-proof-verifier
    title: "Implement ShieldVault tenant-scoped secret purge receipt, complete owner-inventory receipt verifier, and signed TenantRetirementProof"
  - subtask_ref: retirement-proof-tests
    title: "Add tests covering missing/unknown owner rejection, permanent retired tombstone, and proof signature verification"
```

### task: brain-tenant-inventory-and-erasure-receipts

```yaml
task_ref: brain-tenant-inventory-and-erasure-receipts
target: "Implement Brain tenant inventory/retained-under-hold RPCs, intent-gated full-family purge reusing canonical tombstones, and signed owner erasure receipts"
contract_revision: 2
depends_on:
  - tenant-legal-holds-and-erasure-intent
  - B-301
  - P-205:sdk-package-extraction-and-wheel-proof
tags: [default]
scope:
  - packages/core/protos/brain.proto
  - packages/sdk/src/contextunity/sdk/clients/brain/
  - services/brain/src/contextunity/brain/retirement/
  - services/brain/tests/test_tenant_retirement.py
status: planned
invariants:
  - "INV-BRAIN-ERASURE-INTENT-AND-HOLD"
  - "INV-BRAIN-ERASURE-RECEIPT-COMPLETENESS"
acceptance_criteria:
  - "GIVEN a suspended tenant with an active legal/retention hold WHEN Brain inventory/hold activity runs THEN Brain returns exact retained resource refs and performs zero deletions."
  - "GIVEN the B-301 family-registry contract test WHEN run after this task THEN every brain/retirement table has a ContextSnapshot disposition."
  - "GIVEN a suspended tenant with B-301 backup/restore proof, zero holds, and fresh TenantErasureIntent EffectAuthorizationDecision WHEN Brain executes retirement purge THEN all tenant rows across every Brain family are purged idempotently on SQLite and PostgreSQL (preserving non-resurrectable purge tombstones) and a signed owner erasure receipt is emitted."
subtasks:
  - subtask_ref: brain-tenant-inventory-and-hold-refs
    title: "Add Brain tenant family inventory and retained-under-hold reference reporting RPCs"
  - subtask_ref: brain-full-family-purge-and-receipt
    title: "Implement idempotent full-family purge reusing canonical purge tombstones and signed owner erasure receipt generation"
```

### task: tenant-retirement-erasure-workflow-and-cli

```yaml
task_ref: tenant-retirement-erasure-workflow-and-cli
target: "Implement Worker verified tenant retirement workflow across all tenant resource owners, held/PONR handling, and contextunity tenant retire CLI"
contract_revision: 2
depends_on:
  - shield-secret-purge-and-retirement-proof
  - brain-tenant-inventory-and-erasure-receipts
tags: [default]
scope:
  - services/worker/src/contextunity/worker/tenant_lifecycle/
  - services/router/src/contextunity/router/service/tenant_cleanup.py
  - packages/cli/src/contextunity/cli/commands/tenant.py
  - services/worker/tests/test_tenant_retirement.py
  - packages/cli/tests/test_tenant_retire_cli.py
status: planned
invariants:
  - "INV-ERASURE-COMPLETE-OWNER-INVENTORY"
  - "INV-ERASURE-PONR-AND-HELD-ORDER"
acceptance_criteria:
  - "GIVEN a suspended tenant with verified B-301 backup/restore proof, zero legal holds, and fresh TenantErasureIntent EffectAuthorizationDecision WHEN contextunity tenant retire runs on PATH L/T THEN Brain, ShieldVault, Worker, Router, and external-object owners purge tenant data in dependency order and submit signed receipts to Shield for TenantRetirementProof."
  - "GIVEN an active legal hold WHEN retirement runs THEN Worker records retained owner refs, commits held in Shield with access kept revoked, and performs zero erasure; cancellation before PONR restores suspended, while post-PONR retries resume idempotently to completion."
  - "GIVEN an unknown owner, missing backup/restore proof, partial owner failure, or denied/expired EffectAuthorizationDecision WHEN running retirement THEN Worker halts fail-closed without committing retired."
subtasks:
  - subtask_ref: multi-owner-retirement-orchestrator-and-cli
    title: "Implement complete owner inventory, Worker/Router cleanup activities, ordered receipt collector, held/PONR transitions, and contextunity tenant retire CLI"
  - subtask_ref: retirement-orchestration-tests
    title: "Add end-to-end PATH L/T tests covering full multi-owner retirement, held no-erase branch, pre-PONR cancel->suspended, and missing-owner halt"
```
