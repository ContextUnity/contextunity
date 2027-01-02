---
id: S-101
title: Paired Effect Authorization Policy and ADR-0015 Envelope-Encrypted External-Object Offload
doc_type: contract
status: planned
services:
- shield
- brain
- worker
- core
release: '0.10'
depends_on:
- S-002
- P-002
- W-001
guidance:
  hitl: pro
owners:
- packages/core/protos/shield.proto
- packages/core/src/contextunity/core/sdk/effects.py
- services/shield/src/contextunity/shield/crypto/
- services/shield/src/contextunity/shield/effects/
- services/brain/src/contextunity/brain/offload/
- services/worker/src/contextunity/worker/jobs/offload.py
- services/shield/src/contextunity/shield/config.py
- services/shield/src/contextunity/shield/service/handlers/effects.py
- services/shield/tests/test_effect_authorization.py
- packages/core/src/contextunity/core/sdk/offload.py
- services/shield/src/contextunity/shield/service/handlers/envelope.py
- services/shield/tests/test_envelope_dek.py
- services/worker/src/contextunity/worker/trace_artifact_archive.py
- services/brain/tests/test_encrypted_offload.py
- services/worker/tests/test_encrypted_offload.py
- tests/integration_inproc/shield/
invariants:
- 'INV-EFFECT-AUTH-BEFORE-PROVIDER: No external provider write (S3/R2/MinIO/sandbox/external effect) executes without a fresh, intent-bound Shield EffectAuthorizationDecision and durably committed SecurityAuditRecord; gate-off, deny, request_human_review, unavailable, stale, or mismatched decisions prove zero provider calls.'
- 'INV-ADR0015-ENVELOPE-DEK-CIPHERTEXT: Shield KEK never leaves Shield; large/streamed external objects use Shield-issued KEK-wrapped ephemeral per-object DEKs held in Worker memory strictly for one chunked AES-256-GCM stream (zero disk/DB key persistence), producing ciphertext-only external storage and a Shield-signed ObjectProtectionReceipt + EncryptedExternalObjectRef.'
- 'INV-DOMAIN-POINTER-OWNERSHIP: Brain owns payload classification, cold-archive admission, and revision-checked CAS pointer commits; Worker executes bounded PATH L / PATH T streaming I/O and readback verification without mutating Brain tables directly.'
---

# Paired Effect Authorization Policy and `ADR-0015` Envelope-Encrypted External-Object Offload

## Outcome and Purpose

Deliver the paired architectural gate required by [ADR-0015](../../adr/0015-encrypted-external-object-offload.md) using Brain's `ExecutionTraceArtifact/v1` cold-archive path (`P-002` / `S3TraceArtifactArchive`) as the first real production caller:

1. **Core/Shield Effect Authorization (`shield.yml: effects.authorization_gate_enabled`, `effects.policy_bundle_ref`)**: closed typed `ExternalObjectWriteIntent`, `EffectAuthorizationDecision` (`allow | deny | request_human_review`), deadline/attempt/idempotency binding, and Shield evaluation backed by atomic `SecurityAuditRecord` commits.
2. **ADR-0015 Envelope Encryption (`shield.yml: cipher.external_object.enabled`)**: discriminated `ObjectRef` union (`TrustedLocalObjectRef` vs `EncryptedExternalObjectRef`), Shield `KEK`-wrapped ephemeral per-object `DEK` (`(wrapping_key_epoch, wrapped_dek)`), chunked `AES-256-GCM` streaming cipher whose AAD binds immutable payload identity `(tenant, project, purpose, object_id, schema_version, chunk_index)` (kept distinct from mutable `wrapping_key_epoch` so `S-201` metadata-only `KEK` re-wraps preserve ciphertext decryptability), and signed `ObjectProtectionReceipt` (preserving bounded `TraceArtifactProtector` capture non-regressed).
3. **Brain -> Worker (`PATH L`/`PATH T`) -> Shield -> S3/MinIO -> Brain vertical slice (`brain.yml: external_object_offload.enabled`, `worker.yml: object_offload.*`)**: extend Brain trace-artifact cold archiving over `W-001` dual-runtime with pre-PUT decision verification, ciphertext readback verification, signed receipt validation, and Brain revision-checked CAS `cold` transition.

The effect policy evaluator lives in a new `shield/effects/` package. The old
`shield/policy.py` PolicyEngine had no request-path caller and is deleted by
[S-003](archive/S-003-shield-service-hardening.md); nothing here revives it.

`packages/core/protos/shield.proto` sequencing: S-101 edits it first in `0.10`,
then [S-202](S-202-constitution-lab-artifact-gate.md) and
[S-301](S-301-tenant-lifecycle-authority.md) (both `0.10`, serialized by task
dependencies), then [S-201](S-201-atomic-shadow-swap-and-security-evidence.md)
(`0.11`) and [S-302](S-302-tenant-erasure-authority.md) (`0.14`). Each adds
messages and RPCs only and never renumbers existing fields.

---

## Tasks in this milestone

### task: effect-authorization-contracts-and-engine

```yaml
task_ref: effect-authorization-contracts-and-engine
target: "Define closed EffectIntent/EffectAuthorizationDecision contracts and implement Shield policy evaluation (effects.authorization_gate_enabled, effects.policy_bundle_ref) with atomic SecurityAuditRecord commit"
contract_revision: 2
depends_on:
  - S-002
tags: [default]
scope:
  - packages/core/protos/shield.proto
  - packages/core/src/contextunity/core/sdk/effects.py
  - services/shield/src/contextunity/shield/config.py
  - services/shield/src/contextunity/shield/effects/
  - services/shield/src/contextunity/shield/service/handlers/effects.py
  - services/shield/tests/test_effect_authorization.py
status: planned
invariants:
  - "INV-EFFECT-AUTH-BEFORE-PROVIDER"
acceptance_criteria:
  - "GIVEN a valid ExternalObjectWriteIntent and effects.authorization_gate_enabled=true WHEN evaluated by Shield THEN Shield returns a signed EffectAuthorizationDecision bound to intent digest, tenant/project, deadline, attempt, and idempotency key after committing SecurityAuditRecord."
  - "GIVEN gate-off, denied, request_human_review, expired, or audit-unavailable paths WHEN evaluated THEN Shield fails closed without returning an allow decision."
subtasks:
  - subtask_ref: effect-auth-core-proto-contracts
    title: "Add closed ExternalObjectWriteIntent and EffectAuthorizationDecision schemas and Shield RPC/SDK contracts"
  - subtask_ref: shield-effect-evaluator
    title: "Implement Shield effect policy evaluator, C0 config resolution, and atomic SecurityAuditRecord commit"
```

### task: adr0015-envelope-dek-and-protection-receipts

```yaml
task_ref: adr0015-envelope-dek-and-protection-receipts
target: "Implement Shield KEK-wrapped ephemeral per-object DEK session, chunked AES-256-GCM stream helper, discriminated ObjectRef union, and signed ObjectProtectionReceipt"
contract_revision: 2
depends_on:
  - effect-authorization-contracts-and-engine
tags: [default]
scope:
  - packages/core/protos/shield.proto
  - packages/core/src/contextunity/core/sdk/offload.py
  - services/shield/src/contextunity/shield/crypto/
  - services/shield/src/contextunity/shield/service/handlers/envelope.py
  - services/shield/tests/test_envelope_dek.py
status: planned
invariants:
  - "INV-ADR0015-ENVELOPE-DEK-CIPHERTEXT"
acceptance_criteria:
  - "GIVEN cipher.external_object.enabled=true and an authorized ExternalOffloadCandidate context WHEN requesting an object protection session THEN Shield issues a KEK-wrapped DEK carrying wrapping_key_epoch while chunked AES-256-GCM framing binds immutable payload AAD (tenant/project/purpose/object_id/schema_version/chunk_index) to detect truncation or reordering, and Shield signs an ObjectProtectionReceipt + EncryptedExternalObjectRef without exposing KEK."
  - "GIVEN existing P-002 TraceArtifactProtector capture/readback tests WHEN run THEN all bounded trace-artifact contracts remain green."
subtasks:
  - subtask_ref: discriminated-object-ref-and-envelope-dek
    title: "Define TrustedLocalObjectRef | EncryptedExternalObjectRef union, Shield DEK wrap/unwrap RPCs, and signed ObjectProtectionReceipt"
  - subtask_ref: chunked-aead-stream-and-crypto-tests
    title: "Implement bounded chunked AES-256-GCM stream sealer/opener with AAD/chunk-index tamper and epoch-mismatch tests"
```

### task: brain-worker-authorized-offload-vertical-slice

```yaml
task_ref: brain-worker-authorized-offload-vertical-slice
target: "Wire Brain ExecutionTraceArtifact cold-archive -> Worker PATH L/T streaming offload -> Shield EffectAuthorization + Envelope DEK -> S3/MinIO readback -> Brain CAS pointer commit"
contract_revision: 2
depends_on:
  - adr0015-envelope-dek-and-protection-receipts
  - P-002
  - W-001
tags: [default]
scope:
  - services/brain/src/contextunity/brain/offload/
  - services/worker/src/contextunity/worker/trace_artifact_archive.py
  - services/worker/src/contextunity/worker/jobs/offload.py
  - services/brain/tests/test_encrypted_offload.py
  - services/worker/tests/test_encrypted_offload.py
  - tests/integration_inproc/shield/
status: planned
invariants:
  - "INV-EFFECT-AUTH-BEFORE-PROVIDER"
  - "INV-ADR0015-ENVELOPE-DEK-CIPHERTEXT"
  - "INV-DOMAIN-POINTER-OWNERSHIP"
acceptance_criteria:
  - "GIVEN a finalized Brain ExecutionTraceArtifact and approved EffectAuthorizationDecision WHEN archived via Worker on PATH L and PATH T THEN Worker streams ciphertext to S3/MinIO, zeroes ephemeral DEK in memory, verifies readback and Shield ObjectProtectionReceipt, and Brain atomically CAS-commits EncryptedExternalObjectRef before dropping hot bytes."
  - "GIVEN gate-off, deny, request_human_review, Shield-unavailable, expired-deadline, receipt mismatch, or Brain CAS conflict WHEN offload runs THEN zero unauthorized provider PUTs commit and hot Brain payload remains intact."
subtasks:
  - subtask_ref: worker-dual-runtime-offload-adapter
    title: "Implement shared run_encrypted_object_offload PATH L/T adapter with pre-PUT decision verification, zeroed in-memory DEK, and readback check"
  - subtask_ref: brain-archive-cas-and-zero-call-proofs
    title: "Extend Brain cold-archive lifecycle (external_object_offload.enabled) to commit EncryptedExternalObjectRef and prove zero provider calls on all deny/fail paths"
```
