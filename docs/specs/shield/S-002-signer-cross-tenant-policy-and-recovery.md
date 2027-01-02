---
id: S-002
title: Production Ed25519/KMS Signer, Non-Self-Widening Cross-Tenant Policy Authority, and Recovery Proof
doc_type: contract
status: planned
services:
- shield
- cli
release: '0.7'
depends_on:
- S-001
- S-003
guidance:
  hitl: pro
owners:
- services/shield/src/contextunity/shield/signing/
- services/shield/src/contextunity/shield/platform_admin.py
- services/shield/src/contextunity/shield/service/handlers/pki_policy.py
- services/shield/src/contextunity/shield/revocation.py
- services/shield/src/contextunity/shield/config.py
- services/shield/src/contextunity/shield/db/pki.py
- services/shield/tests/signing/
- services/shield/src/contextunity/shield/service/handlers/pki_session.py
- packages/cli/src/contextunity/cli/commands/shield_policy.py
- docs/architecture/security-model.md
- services/shield/tests/test_cross_tenant_policy.py
- services/shield/src/contextunity/shield/db/
- services/shield/tests/test_authority_recovery.py
invariants:
- 'INV-SHIELD-PLATFORM-ADMIN-PRINCIPAL: A platform-admin principal is a Shield-issued token whose signed principal_kind claim is platform_admin, minted only from operator credentials provisioned outside any project; project-owned credentials, project admin tokens, and attenuation can never produce it. Every later milestone that names platform-admin authority (S-102 CLI, S-301 tenant lifecycle, S-302 retirement) consumes this definition.'
- 'INV-SHIELD-NO-PLAINTEXT-PROD: C0 shield.yml signer.production_authority rejects PLAINTEXT signing/storage posture fail-closed outside explicit local dev mode; production signatures require Ed25519 or KMS authority.'
- 'INV-SHIELD-NON-WIDENING-POLICY: Project-owned credentials in SyncProjectPolicy and IssueSessionToken are strictly attenuation-only (may preserve or narrow existing tenants, never add new tenants); only a separately verified platform-admin principal may create, widen, supersede, or revoke versioned cross-tenant grants with an atomic SecurityAuditRecord.'
- 'INV-SHIELD-MONOTONIC-RECOVERY: Restored Shield authority preserves key epochs, signer metadata, cross-tenant grant versions, and revocation generations; older restored state can never lower current revocation or epoch watermarks.'
---

# Production Ed25519/KMS Signer, Non-Self-Widening Cross-Tenant Policy Authority, and Recovery Proof

## Outcome and Purpose

Harden Shield into a production cryptographic authority on top of `S-001`:

1. **Production Signer authority (`shield.yml: signer.production_authority`)**: block `PLAINTEXT` outside explicit local dev and unify Ed25519 / `signing/kms.py` key-epoch rotation metadata.
2. **Define the platform-admin principal and close the `PKIHandler.sync_project_policy` self-widening vulnerability**: define the `platform-admin` principal contract here (it was previously first defined by `S-102` in `0.11`, after this milestone already relied on it), make project-owned `shield-admin:{project_id}` credentials strictly attenuation-only (closing the live `set_tenants` / CLI `--tenants` escalation), and add versioned cross-tenant grants with `SecurityAuditRecord`. The 636-LOC `delegation.py` and `policy.py` have no request-path caller and are deleted by [S-003](archive/S-003-shield-service-hardening.md); this milestone does not decompose them.

The cross-tenant `SyncProjectPolicy` hotfix of 2026-12-03 (audit `C7`,
`service/handlers/pki_policy.py:67-86`) partially addresses the
`cross-tenant-policy-and-platform-admin-principal` task; re-verify its scope
before the first claim.

`signing/kms.py` has no production caller today (audit `S9`); the
`production-signer-authority` task either wires it as the KMS signer or deletes
it.
3. **Minimum cryptographic recovery proof**: prove key epochs, signer metadata, grant versions, revocation generations, and audit authority survive backup/restore without allowing epoch or revocation rollback.

---

## Tasks in this milestone

### task: production-signer-authority

```yaml
task_ref: production-signer-authority
target: "Enforce Ed25519/KMS production signing authority (signer.production_authority) with key-epoch tracking and fail-closed rejection of PLAINTEXT outside explicit local dev"
contract_revision: 3
depends_on:
  - S-001
  - S-003:master-key-purpose-separation
tags: [default]
scope:
  - services/shield/src/contextunity/shield/signing/
  - services/shield/src/contextunity/shield/config.py
  - services/shield/src/contextunity/shield/db/pki.py
  - services/shield/tests/signing/
status: planned
invariants:
  - "INV-SHIELD-NO-PLAINTEXT-PROD"
acceptance_criteria:
  - "GIVEN production or prodlike posture configured with PLAINTEXT signing/storage or signer.production_authority=true without Ed25519/KMS keys WHEN Shield starts or signs a payload THEN startup/signing fails closed with ConfigurationError."
  - "GIVEN Ed25519 or KMS signer with rotated key epochs WHEN signing and verifying payloads THEN active and grace-period epochs verify deterministically while revoked epochs fail closed."
  - "S9 (signing/kms.py has no production caller): GIVEN the task's end state WHEN signing/kms.py is inspected THEN it is either the wired KMS signer with a production caller and tests, or deleted."
subtasks:
  - subtask_ref: forbid-plaintext-prod
    title: "Wire shield.yml signer.production_authority and enforce fail-closed PLAINTEXT rejection outside explicit local dev"
  - subtask_ref: signer-epoch-rotation-tests
    title: "Add Ed25519 and KMS signer epoch rotation and verification tests"
```

### task: cross-tenant-policy-and-platform-admin-principal

```yaml
task_ref: cross-tenant-policy-and-platform-admin-principal
target: "Define the platform-admin principal contract, close PKIHandler.sync_project_policy tenant self-widening, and introduce audited platform-admin versioned cross-tenant grants"
contract_revision: 3
depends_on:
  - production-signer-authority
tags: [default]
scope:
  - services/shield/src/contextunity/shield/platform_admin.py
  - services/shield/src/contextunity/shield/db/pki.py
  - services/shield/src/contextunity/shield/service/handlers/pki_session.py
  - services/shield/src/contextunity/shield/service/handlers/pki_policy.py
  - packages/cli/src/contextunity/cli/commands/shield_policy.py
  - docs/architecture/security-model.md
  - services/shield/tests/test_cross_tenant_policy.py
status: planned
invariants:
  - "INV-SHIELD-PLATFORM-ADMIN-PRINCIPAL"
  - "INV-SHIELD-NON-WIDENING-POLICY"
acceptance_criteria:
  - "GIVEN a token minted from a project credential, a project admin token, or any attenuation of them WHEN presented as platform-admin THEN Shield rejects it; only a token minted from platform operator credentials carries the signed principal_kind=platform_admin claim."
  - "GIVEN a project-owned credential calling SyncProjectPolicy or CLI --tenants with any tenant outside its current platform-granted ceiling WHEN evaluated by Shield THEN the call fails closed with PERMISSION_DENIED and emits a SecurityAuditRecord; narrowing to a subset succeeds."
  - "GIVEN a verified platform-admin principal creating, superseding, or revoking a cross-tenant grant for project A WHEN committed THEN grant version and SecurityAuditRecord commit atomically and IssueSessionToken enforces the exact active grant version."
subtasks:
  - subtask_ref: platform-admin-principal-contract
    title: "Define and document the platform-admin principal kind and its issuance path"
  - subtask_ref: platform-admin-grant-and-non-widening-sync
    title: "Restrict SyncProjectPolicy to attenuation-only for project credentials, add audited platform-admin cross-tenant grants, and replace self-widening characterization tests with project-A-to-tenant-B denial proofs"
```

### task: authority-recovery-proof

```yaml
task_ref: authority-recovery-proof
target: "Implement minimum Shield authority backup/restore verification proving monotonic key epochs, grant versions, revocation generations, and encrypted-object decryptability"
contract_revision: 2
depends_on:
  - cross-tenant-policy-and-platform-admin-principal
tags: [default]
scope:
  - services/shield/src/contextunity/shield/revocation.py
  - services/shield/src/contextunity/shield/db/
  - services/shield/tests/test_authority_recovery.py
status: planned
invariants:
  - "INV-SHIELD-MONOTONIC-RECOVERY"
acceptance_criteria:
  - "GIVEN a backed-up and restored Shield authority state WHEN verifying a previously protected TraceArtifactProtector object and revoked token/grant THEN the valid object remains decryptable while revoked tokens and superseded grants stay rejected."
  - "GIVEN an older restored snapshot carrying lower epoch, grant, or revocation watermarks than active authority WHEN imported THEN Shield rejects downgrade fail-closed and leaves restored state non-actionable if recovery authority is unavailable."
subtasks:
  - subtask_ref: recovery-watermark-guard
    title: "Enforce monotonic epoch, grant-version, and revocation generation guards on authority restore"
  - subtask_ref: recovery-proof-fixture-tests
    title: "Add end-to-end backup/restore and downgrade-rejection proof tests"
```
