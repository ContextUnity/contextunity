---
id: S-301
title: Tenant Lifecycle State Authority, Instant Suspend Revocation, Worker Provisioning, and Tenant CLI
doc_type: contract
status: planned
services:
- shield
- worker
- cli
- core
- sdk
release: '0.10'
depends_on:
- S-002
- W-001
- S-101
- S-202
- P-205
guidance:
  hitl: pro
owners:
- packages/core/protos/shield.proto
- packages/sdk/src/contextunity/sdk/clients/shield.py
- services/shield/src/contextunity/shield/db/tenant_lifecycle.py
- services/shield/src/contextunity/shield/service/handlers/tenant_lifecycle.py
- services/shield/src/contextunity/shield/revocation.py
- services/worker/src/contextunity/worker/tenant_lifecycle/
- packages/cli/src/contextunity/cli/commands/tenant.py
- packages/core/src/contextunity/core/sdk/tenant_lifecycle.py
- services/shield/tests/test_tenant_lifecycle.py
- services/shield/src/contextunity/shield/service/handlers/pki_session.py
- services/shield/tests/test_tenant_suspend_revocation.py
- services/worker/tests/test_tenant_lifecycle.py
- packages/cli/tests/test_tenant_cli.py
invariants:
- 'INV-TENANT-SHIELD-AUTHORITY: Shield is the sole lifecycle state authority for tenant states (provisioning | active | suspended | retiring | held | retired) and monotonic tenant revision numbers. This milestone implements provisioning, active, and suspended transitions and reserves retiring, held, and retired in the closed enum; only S-302 admits transitions into them, and an attempt here fails closed.'
- 'INV-TENANT-SUSPEND-REVOCATION: Transitioning a tenant to suspended atomically increments its revocation generation and rejects existing and new tokens for that tenant fail-closed.'
- 'INV-TENANT-ORCHESTRATION-IDEMPOTENT: Worker tenant provision, suspend, and resume workflows are idempotent on PATH L and PATH T, respect Shield S-301 as sole lifecycle state authority, and never create a second tenant registry in Worker, Brain, or CLI.'
---

# Tenant Lifecycle State Authority, Instant Suspend Revocation, Worker Provisioning, and Tenant CLI

## Outcome and Purpose

Deliver the end-to-end tenant lifecycle authority and orchestration surface in `0.10`: Shield-owned durable tenant lifecycle registry with atomic state transitions, monotonic revisions, and instant token revocation on `suspend`; idempotent Worker provisioning, active-job drain, and safe resume workflows on `PATH L`/`PATH T`; and typed `contextunity tenant create|status|suspend|resume` CLI commands.

Admin commands require the platform-admin principal defined by
[S-002](S-002-signer-cross-tenant-policy-and-recovery.md). The `shield.proto`
edit is serialized after [S-101](S-101-effect-authorization-and-encrypted-offload.md)
and [S-202](S-202-constitution-lab-artifact-gate.md) in the same release, and
the Shield client lives in the SDK package delivered by
[P-205](../platform/P-205-lightweight-sdk-packaging-and-lazy-imports.md).

---

## Tasks in this milestone

### task: tenant-lifecycle-state-registry

```yaml
task_ref: tenant-lifecycle-state-registry
target: "Implement Shield durable tenant lifecycle state/revision registry with closed state-machine transitions and SecurityAuditRecord commits"
contract_revision: 2
depends_on:
  - S-002
  - S-202:constitution-gate-rpc-and-sdk
tags: [default]
scope:
  - packages/core/protos/shield.proto
  - packages/core/src/contextunity/core/sdk/tenant_lifecycle.py
  - services/shield/src/contextunity/shield/db/tenant_lifecycle.py
  - services/shield/src/contextunity/shield/service/handlers/tenant_lifecycle.py
  - services/shield/tests/test_tenant_lifecycle.py
status: planned
invariants:
  - "INV-TENANT-SHIELD-AUTHORITY"
acceptance_criteria:
  - "GIVEN valid tenant lifecycle transitions (provisioning -> active <-> suspended) WHEN executed through Shield THEN monotonic revision advances and every transition commits a SecurityAuditRecord."
  - "GIVEN an invalid transition or stale expected_revision WHEN requested THEN Shield rejects fail-closed with conflict/invalid-state error."
subtasks:
  - subtask_ref: tenant-state-schema-and-rpcs
    title: "Add tenant lifecycle state table, closed transition matrix, and Shield RPC/SDK contracts"
  - subtask_ref: tenant-state-transition-tests
    title: "Add unit and storage tests covering valid transitions, CAS revision conflicts, and invalid state rejections"
```

### task: tenant-suspend-instant-revocation

```yaml
task_ref: tenant-suspend-instant-revocation
target: "Bind tenant suspension to atomic Shield revocation generation bumps rejecting active and newly requested tenant tokens fail-closed"
contract_revision: 1
depends_on:
  - tenant-lifecycle-state-registry
tags: [default]
scope:
  - services/shield/src/contextunity/shield/revocation.py
  - services/shield/src/contextunity/shield/service/handlers/pki_session.py
  - services/shield/tests/test_tenant_suspend_revocation.py
status: planned
invariants:
  - "INV-TENANT-SUSPEND-REVOCATION"
acceptance_criteria:
  - "GIVEN an active tenant with issued session/service tokens WHEN suspended in Shield THEN existing tokens fail verification and new token issuance for that tenant is rejected immediately."
  - "GIVEN a suspended tenant explicitly resumed to active WHEN verified THEN new token issuance succeeds while previously revoked tokens remain invalid."
subtasks:
  - subtask_ref: suspend-revocation-binding
    title: "Couple tenant suspend transition with atomic revocation generation update in Shield"
  - subtask_ref: suspend-revocation-proof-tests
    title: "Add tests proving immediate revocation on suspend and non-resurrection of old tokens on resume"
```

### task: tenant-provision-suspend-workflows-and-cli

```yaml
task_ref: tenant-provision-suspend-workflows-and-cli
target: "Implement idempotent Worker tenant provision, suspend-drain, and resume workflows on PATH L/T plus contextunity tenant CLI commands coordinated against Shield S-301"
contract_revision: 3
depends_on:
  - tenant-suspend-instant-revocation
  - W-001
  - P-205:sdk-package-extraction-and-wheel-proof
tags: [default]
scope:
  - packages/sdk/src/contextunity/sdk/clients/shield.py
  - services/worker/src/contextunity/worker/tenant_lifecycle/
  - packages/cli/src/contextunity/cli/commands/tenant.py
  - services/worker/tests/test_tenant_lifecycle.py
  - packages/cli/tests/test_tenant_cli.py
status: planned
invariants:
  - "INV-TENANT-ORCHESTRATION-IDEMPOTENT"
acceptance_criteria:
  - "GIVEN an authorized admin invoking contextunity tenant create/suspend/resume WHEN executed on PATH L or PATH T THEN Shield commits state/revocation first and Worker initializes or drains current-owner tenant work idempotently against the exact Shield revision."
  - "GIVEN a stale Shield revision, non-admin caller, or unavailable Shield authority WHEN triggered THEN orchestration fails closed without mutating tenant resources."
subtasks:
  - subtask_ref: tenant-lifecycle-worker-runtime-and-cli
    title: "Implement engine-neutral tenant provision/suspend/resume runtime, PATH L/T adapters, and contextunity tenant CLI commands"
  - subtask_ref: tenant-orchestration-tests
    title: "Add idempotency, drain, stale-revision rejection, CLI auth, and PATH L/T parity tests"
```
