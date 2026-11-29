---
id: S-001
title: "ShieldVault PostgreSQL Backend, Live Secret Auth Parity, and Canonical SecurityAudit"
doc_type: contract
status: planned
services:
  - shield
  - core
  - router
release: "0.7"
owners:
  - services/shield/src/contextunity/shield/secrets/
  - services/shield/src/contextunity/shield/service/
  - services/shield/src/contextunity/shield/audit.py
  - services/shield/src/contextunity/shield/db/
  - services/router/src/contextunity/router/cortex/shadower/
depends_on:
  - P-001
invariants:
  - "INV-SHIELD-LIVE-SECRET-AUTH: All live ShieldService secret RPCs enforce exact project/path/tenant/agent-binding authorization through the canonical SecretsHandler policy with zero direct backend bypasses."
  - "INV-SHIELD-PG-VAULT-PARITY: PgSecretStore provides encrypted-at-rest multi-instance secret persistence with project-scoped isolation and full contract parity with SqliteSecretStore; unsupported external Vault backends fail closed without dead production stubs."
  - "INV-SHIELD-CANONICAL-AUDIT: SecurityAuditRecord is persisted durably inside a transactional repository + outbox as the sole authoritative security-decision ledger, separate from JSONL logs, Execution Trace, and UDB."
---

# ShieldVault PostgreSQL Backend, Live Secret Auth Parity, and Canonical SecurityAudit

## Outcome and Purpose

Close the live secret-authorization bypass in `ShieldService`, deliver production multi-instance secret storage (`PgSecretStore`), and establish the canonical transactional `SecurityAuditRecord` ledger required before Effect Authorization (`S-101`):

1. **Rework live `ShieldService` secret RPCs**: route `GetSecret`, `PutSecret`, `ListSecrets`, and `RotateSecret` through strict `SecretsHandler` authorization (fixing the direct `self.secrets.backend` bypass and duplicate `_resolve_tenant_id` call in `shield_service.py`), and remove the unimplemented `VAULT` enum stub from `secrets/factory.py`.
2. **Deliver `PgSecretStore`**: PostgreSQL-backed encrypted secret storage with project-scoped isolation and schema migrations.
3. **Deliver `SecurityAuditRecord` foundation**: durable metadata-only security audit repository and transactional outbox (replacing JSONL-only `audit.py` for authoritative decisions).

---

## Tasks in this milestone

### task: live-secret-auth-parity

```yaml
task_ref: live-secret-auth-parity
target: "Route live ShieldService secret RPCs through strict SecretsHandler project/path/tenant authorization and remove dead VAULT NotImplementedError stub"
contract_revision: 1
depends_on:
  - P-001
tags: [default]
scope:
  - services/shield/src/contextunity/shield/service/shield_service.py
  - services/shield/src/contextunity/shield/service/handlers/secrets.py
  - services/shield/src/contextunity/shield/secrets/factory.py
  - services/shield/src/contextunity/shield/config.py
  - services/shield/tests/test_live_secret_auth.py
status: planned
invariants:
  - "INV-SHIELD-LIVE-SECRET-AUTH"
acceptance_criteria:
  - "GIVEN a live gRPC GetSecret/PutSecret/ListSecrets/RotateSecret call with cross-project, cross-tenant, or unapproved secret path WHEN served by ShieldService THEN authorization runs through SecretsHandler and rejects fail-closed with PERMISSION_DENIED."
  - "GIVEN secret backend config requesting removed unimplemented vault type WHEN resolved by create_secret_backend THEN configuration fails closed with ShieldSecretBackendError."
subtasks:
  - subtask_ref: wire-secrets-handler-in-service
    title: "Delegate ShieldService secret RPCs to SecretsHandler and fix RotateSecret duplicate tenant resolution"
  - subtask_ref: remove-dead-vault-stub
    title: "Remove unimplemented VAULT backend stub from factory/config and prove fail-closed rejection"
  - subtask_ref: live-secret-auth-inproc-tests
    title: "Add in-process gRPC tests proving strict project/path/tenant enforcement on live ShieldService"
```

### task: pg-secret-store-and-project-scope

```yaml
task_ref: pg-secret-store-and-project-scope
target: "Implement PgSecretStore with encrypted-at-rest secret persistence, versioning, rotation, and closed project-scoped secret isolation"
contract_revision: 1
depends_on:
  - live-secret-auth-parity
tags: [default]
scope:
  - services/shield/src/contextunity/shield/secrets/
  - services/shield/src/contextunity/shield/db/
  - services/shield/tests/test_pg_secret_store.py
status: planned
invariants:
  - "INV-SHIELD-PG-VAULT-PARITY"
acceptance_criteria:
  - "GIVEN PgSecretStore configured with a valid master key WHEN secrets are written, versioned, listed, and rotated across tenants/projects THEN ciphertext at rest is isolated per tenant/project and matches SqliteSecretStore contract semantics."
  - "GIVEN PgSecretStore started without a valid encryption key in production posture WHEN initialized THEN startup fails closed."
subtasks:
  - subtask_ref: pg-secret-store-schema-and-adapter
    title: "Implement PgSecretStore schema, encrypted CRUD/rotation, and factory wiring"
  - subtask_ref: secret-store-parity-tests
    title: "Add parity contract tests covering project-scoped isolation, rotation, TTL, and fail-closed startup"
```

### task: canonical-security-audit-repository

```yaml
task_ref: canonical-security-audit-repository
target: "Implement durable transactional SecurityAuditRecord repository and outbox for authoritative metadata-only security decisions"
contract_revision: 1
depends_on:
  - P-001
tags: [default]
scope:
  - services/shield/src/contextunity/shield/audit.py
  - services/shield/src/contextunity/shield/db/
  - services/shield/src/contextunity/shield/schemas.py
  - services/shield/tests/test_security_audit.py
status: planned
invariants:
  - "INV-SHIELD-CANONICAL-AUDIT"
acceptance_criteria:
  - "GIVEN an authoritative Shield decision WHEN committed THEN one metadata-only SecurityAuditRecord and outbox entry are written atomically with zero raw secrets/plaintext payloads."
  - "GIVEN an audit repository write failure WHEN committing a security decision THEN the decision fails closed rather than returning an unaudited allow."
subtasks:
  - subtask_ref: security-audit-models-and-store
    title: "Define typed SecurityAuditRecord schema and SQLite/PostgreSQL transactional repository + outbox"
  - subtask_ref: audit-fail-closed-tests
    title: "Add unit and storage tests proving atomic commit, metadata-only redaction, and fail-closed write failure"
```

### task: routershadower-persistent-project-pii-key

```yaml
task_ref: routershadower-persistent-project-pii-key
target: "Store persistent per-project PII masking key in ShieldVault and wire RouterShadower to resolve it for cross-request deterministic masking"
contract_revision: 1
depends_on:
  - pg-secret-store-and-project-scope
tags: [default]
scope:
  - services/shield/src/contextunity/shield/secrets/
  - services/router/src/contextunity/router/cortex/shadower/
  - services/router/tests/cortex/test_shadower.py
  - services/shield/tests/test_shadower_pii_key.py
status: planned
invariants:
  - "INV-SHIELD-LIVE-SECRET-AUTH"
  - "INV-SHIELD-PG-VAULT-PARITY"
acceptance_criteria:
  - "GIVEN a project running with Shield enabled WHEN RouterShadower initializes PII masking across multiple requests THEN it resolves the project-scoped persistent PII key via authorized ShieldVault RPCs and produces consistent deterministic pseudonyms within the project while failing closed on cross-project or missing-key access."
subtasks:
  - subtask_ref: shield-project-pii-key-provisioning
    title: "Provision and serve project-scoped persistent PII key through canonical SecretsHandler"
  - subtask_ref: routershadower-shield-key-wiring
    title: "Wire RouterShadower anonymizer/masking to fetch and cache project PII key from Shield with rotation and fail-closed tests"
```
