---
id: S-201
title: Envelope KEK Rotation / Shadow Swap, Signed _audit Findings, and Security Evidence Query
doc_type: contract
status: planned
services:
- shield
- brain
- worker
- core
- sdk
release: '0.11'
depends_on:
- S-101
- W-101
- P-205
- S-301
guidance:
  hitl: pro
owners:
- packages/core/protos/shield.proto
- packages/core/src/contextunity/core/sdk/security_evidence.py
- services/shield/src/contextunity/shield/crypto/
- services/shield/src/contextunity/shield/signing/
- services/shield/src/contextunity/shield/service/handlers/security_evidence.py
- services/brain/src/contextunity/brain/offload/
- services/worker/src/contextunity/worker/jobs/kek_rotation.py
- services/shield/tests/test_kek_rotation.py
- services/brain/tests/test_shadow_swap.py
- services/worker/tests/test_kek_rotation_job.py
- packages/core/src/contextunity/core/sdk/audit_findings.py
- services/shield/src/contextunity/shield/service/handlers/audit_findings.py
- services/shield/tests/test_signed_audit_findings.py
- packages/sdk/src/contextunity/sdk/clients/shield.py
- services/shield/tests/test_security_evidence_query.py
invariants:
- 'INV-SHIELD-ENVELOPE-ROTATION-AND-SHADOW-SWAP: Routine KEK epoch rotation performs O(1) metadata-only wrapped_dek re-wrapping in Shield + Brain version-checked pointer CAS without re-uploading S3 object bytes; full Worker PATH L/T shadow ciphertext replacement runs only on explicit emergency DEK/object re-encryption with grace-window live-ref verification.'
- 'INV-SHIELD-SIGNED-AUDIT-FINDINGS: Derived _audit security/governance findings require a Shield-verified signature envelope bound to issuer, subject_tenant_id, subject digest, and key epoch, carrying zero raw tenant evidence.'
- 'INV-SHIELD-TYPED-EVIDENCE-QUERY: SecurityEvidenceQuery returns bounded, tenant/project/platform-authorized metadata projections from canonical SecurityAuditRecord storage without exposing raw secrets or direct SQL.'
---

# Envelope `KEK` Rotation / Shadow Swap, Signed `_audit` Findings, and Security Evidence Query

## Outcome and Purpose

Complete the `0.11` Shield rotation and security-evidence contracts consumed by `WorkerAuditor` (`W-201`), `Forge` Security/Tenant Evidence View (`F-201`), `Brain` governance (`B-201`), and `Shield` CLI (`S-102`):

1. **Fast Envelope `KEK` Re-Wrap + Emergency `AtomicShadowSwap` (`shield.yml: atomic_shadow_swap.enabled`, `brain.yml: external_object_offload.rotation_enabled`)**: leverage `S-101` Envelope Encryption so routine `KEK` epoch rotation re-wraps `wrapped_dek` in metadata and CAS-updates Brain's receipt in milliseconds (zero S3 payload re-transfer), while keeping bounded Worker `PATH L`/`PATH T` shadow-ciphertext replacement for explicit emergency object/DEK compromise recovery.
2. **Signed `_audit` finding envelope**: cryptographic signing/verification contract for metadata-only derived findings keyed by `subject_tenant_id`.
3. **Typed `SecurityEvidenceQuery` API**: bounded gRPC/SDK read plane over canonical `SecurityAuditRecord` and `EffectAuthorizationDecision` history.

---

## Tasks in this milestone

### task: envelope-kek-rewrap-and-shadow-swap

```yaml
task_ref: envelope-kek-rewrap-and-shadow-swap
target: "Implement fast O(1) KEK wrapped_dek metadata rotation + Brain CAS commit for routine epoch upgrades, and bounded Worker PATH L/T shadow ciphertext swap for emergency DEK rotation"
contract_revision: 3
depends_on:
  - S-101
  - W-101
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/security_evidence.py
  - services/shield/src/contextunity/shield/crypto/
  - services/brain/src/contextunity/brain/offload/
  - services/worker/src/contextunity/worker/jobs/kek_rotation.py
  - services/shield/tests/test_kek_rotation.py
  - services/brain/tests/test_shadow_swap.py
  - services/worker/tests/test_kek_rotation_job.py
status: planned
invariants:
  - "INV-SHIELD-ENVELOPE-ROTATION-AND-SHADOW-SWAP"
acceptance_criteria:
  - "GIVEN routine KEK epoch rotation on an active Brain EncryptedExternalObjectRef WHEN executed THEN Shield re-wraps wrapped_dek under the new wrapping_key_epoch, signs an updated receipt committed via Brain pointer CAS with zero S3 object re-uploads, and subsequent authorized readback/decryption of the existing ciphertext succeeds."
  - "GIVEN explicit emergency DEK/object re-encryption WHEN executed on PATH L or PATH T THEN Worker writes/verifies shadow ciphertext before Brain CAS swap and retains old ciphertext until grace-window live-ref checks pass; any failure leaves the active pointer untouched."
subtasks:
  - subtask_ref: fast-kek-dek-rewrap-and-brain-cas
    title: "Implement O(1) Shield wrapped_dek epoch re-wrap, updated receipt signing, and Brain version-checked pointer CAS"
  - subtask_ref: emergency-shadow-ciphertext-swap-and-tests
    title: "Add bounded Worker PATH L/T shadow-object re-encryption path for compromised DEKs with rollback and grace-window tests"
```

### task: signed-audit-finding-envelope

```yaml
task_ref: signed-audit-finding-envelope
target: "Implement Shield signing and verification contract for derived _audit finding envelopes consumed by WorkerAuditor and Brain"
contract_revision: 2
depends_on:
  - S-101
  - S-301:tenant-lifecycle-state-registry
tags: [default]
scope:
  - packages/core/protos/shield.proto
  - packages/core/src/contextunity/core/sdk/audit_findings.py
  - services/shield/src/contextunity/shield/signing/
  - services/shield/src/contextunity/shield/service/handlers/audit_findings.py
  - services/shield/tests/test_signed_audit_findings.py
status: planned
invariants:
  - "INV-SHIELD-SIGNED-AUDIT-FINDINGS"
acceptance_criteria:
  - "GIVEN a metadata-only derived audit finding payload keyed by subject_tenant_id WHEN signed by Shield THEN verification succeeds only for matching digest, subject_tenant_id, issuer, and active key epoch, rejecting raw-evidence fields, forged signatures, or cross-tenant envelopes fail-closed."
subtasks:
  - subtask_ref: audit-finding-envelope-models
    title: "Define typed SignedAuditFindingEnvelope schema and Shield sign/verify RPCs"
  - subtask_ref: audit-finding-tamper-tests
    title: "Add signature verification and tamper/cross-tenant rejection tests"
```

### task: typed-security-evidence-query

```yaml
task_ref: typed-security-evidence-query
target: "Expose bounded, tenant/project/platform-authorized SecurityEvidenceQuery RPC and SDK client over canonical SecurityAuditRecord storage"
contract_revision: 2
depends_on:
  - signed-audit-finding-envelope
  - P-205:sdk-package-extraction-and-wheel-proof
tags: [default]
scope:
  - packages/core/protos/shield.proto
  - packages/sdk/src/contextunity/sdk/clients/shield.py
  - services/shield/src/contextunity/shield/service/handlers/security_evidence.py
  - services/shield/tests/test_security_evidence_query.py
status: planned
invariants:
  - "INV-SHIELD-TYPED-EVIDENCE-QUERY"
acceptance_criteria:
  - "GIVEN an authorized tenant, project, or platform-admin token WHEN calling SecurityEvidenceQuery by time range, decision outcome, or effect type THEN Shield returns paginated metadata-only SecurityAuditRecord projections enforcing exact scope boundaries."
subtasks:
  - subtask_ref: security-evidence-query-rpc-sdk
    title: "Add SecurityEvidenceQuery RPC, Shield handler, and Core SDK client method"
  - subtask_ref: security-evidence-query-auth-tests
    title: "Add pagination, tenant-isolation, and unauthorized-caller rejection tests"
```
