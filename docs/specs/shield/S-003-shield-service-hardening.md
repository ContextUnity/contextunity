---
id: S-003
title: 'Shield Service Hardening: Bounded Scans, PKI Bootstrap and Policy-Sync Safety, Atomic Secret Store, Purpose-Derived Keys, and Dead-Module Removal'
doc_type: contract
status: planned
services:
- shield
- core
release: '0.6'
depends_on:
- P-001
- P-309
guidance:
  hitl: pro
owners:
- services/shield/src/contextunity/shield/firewall/
- services/shield/src/contextunity/shield/service/handlers/pki_bootstrap.py
- services/shield/src/contextunity/shield/secrets/sqlite_store.py
- services/shield/src/contextunity/shield/key_derivation.py
- services/shield/tests/firewall/
- services/shield/src/contextunity/shield/service/handlers/pki_policy.py
- services/shield/src/contextunity/shield/service/handlers/pki.py
- services/shield/src/contextunity/shield/db/sqlite_access.py
- services/shield/tests/test_pki.py
- services/shield/src/contextunity/shield/cli.py
- services/shield/src/contextunity/shield/admin.py
- services/shield/tests/test_secrets_sqlite.py
- services/shield/tests/test_cli.py
- services/shield/src/contextunity/shield/trace_artifact_protector.py
- services/shield/src/contextunity/shield/config.py
- services/shield/tests/test_master_key_rotation.py
- services/shield/src/contextunity/shield/
- services/shield/AGENTS.md
- packages/core/protos/shield.proto
- services/shield/tests/
- packages/core/src/contextunity/core/grpc_error_classification.py
- packages/core/tests/test_faults.py
- packages/core/src/contextunity/core/shield_pb2_grpc.py
- packages/core/src/contextunity/core/shield_pb2_grpc.pyi
- services/shield/.mise.toml
- services/shield/README.md
- services/shield/.env.example
- services/shield/shield.yaml.example
- infrastructure/.env.services.example
- tests/integration_inproc/test_shield_public_rpc_inproc.py
- services/router/src/contextunity/router/service/shield_client.py
- tests/integration/shield/test_telemetry_process.py
- tests/integration_inproc/conftest.py
- tests/integration_inproc/test_auth_stage_b_e2e.py
- tests/integration_inproc/shield/
- infrastructure/ansible/playbooks/register_tenant.yml
- infrastructure/ansible/tests/test_security_deployment.py
invariants:
- 'INV-SHIELD-SCAN-BOUNDED: Shield scans reject inputs over a configured size cap, run regex work off the event loop with linear-time patterns, and block only at or above the configured severity threshold.'
- 'INV-SHIELD-PKI-SAFE-ROUTING: PKI routing parses key ids structurally instead of by substring, SyncProjectPolicy authenticates before any key-derivation work, runs blocking key derivation and SQLite I/O off the event loop, and returns one indistinguishable error for unknown projects and bad credentials.'
- 'INV-SHIELD-STORE-ATOMIC: Secret put and rotate commit atomically; admin secret resets enforce minimum length and entropy and never take secrets or tokens on argv.'
- 'INV-SHIELD-PURPOSE-KEYS: Each Shield encryption purpose (secret store, trace-artifact protection, session material) uses its own key derived from the master key with HKDF and a purpose label, so rotating one purpose''s key does not make another purpose''s ciphertext unreadable.'
- 'INV-SHIELD-STATUS-CODES: Shield RPC failures return gRPC status codes (NOT_FOUND, PERMISSION_DENIED, INVALID_ARGUMENT) and never an OK response with an in-band error payload.'
---

# Shield Service Hardening

## Outcome and Purpose

Close the non-critical Shield findings from the 2026-12-03 audit (`S1`–`S10`,
`D10`, and the Shield part of `X5`) in `0.6`, before
[S-001](S-001-shieldvault-pg-auth-parity-and-audit.md) and
[S-002](S-002-signer-cross-tenant-policy-and-recovery.md) rework secrets, audit,
and policy in `0.7`. `S1` (project isolation) and `S2` (audit on every RPC) are
admitted into S-001, which owns those seams.

The 2026-12-03 hotfixes for audit `C1` (`secrets/env_store.py`,
`service/handlers/secrets.py`) and `C7` (`service/handlers/pki_policy.py`) edit
files this milestone touches. Re-verify them before the first claim; this
milestone does not re-admit those fixes.

Authority: [shield service](../../architecture/shield-service.md),
[security model](../../architecture/security-model.md),
[ADR-0017](../../adr/0017-auth-runtime-postures-and-signed-project-binding.md).

---

## Tasks in this milestone

### task: scan-input-bounds-and-severity-policy

```yaml
task_ref: scan-input-bounds-and-severity-policy
target: "Cap scan input size, move regex scanning off the event loop with linear-time patterns, and block by configured severity threshold"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - services/shield/src/contextunity/shield/firewall/
  - services/shield/tests/firewall/
  - services/shield/src/contextunity/shield/service/shield_service.py
  - packages/core/src/contextunity/core/grpc_error_classification.py
  - packages/core/tests/test_faults.py
status: planned
invariants:
  - "INV-SHIELD-SCAN-BOUNDED"
acceptance_criteria:
  - "S4 (Scan: no input size cap, quadratic regexes on the event loop, any flag even MEDIUM blocks): GIVEN an input over the size cap WHEN scanned THEN it is rejected with INVALID_ARGUMENT; GIVEN an adversarial input for the previous quadratic patterns WHEN scanned THEN scan time stays linear and other requests keep being served; GIVEN a MEDIUM finding under a HIGH threshold WHEN evaluated THEN the request passes with the finding reported."
  - "AUD-002 U2-101 (firewall/pii.py fail-open and raw yaml.safe_load): GIVEN malformed PII YAML, regex compilation failure, or missing Presidio dependency WHEN PIIValidator loads or scans THEN it fails closed via contextunity.core.parsing.yaml_load with 0 hits on AUDIT-PARSING-YAML-SAFE-LOAD-SINGLE-OWNER."
```

### task: pki-bootstrap-and-policy-sync-hardening

```yaml
task_ref: pki-bootstrap-and-policy-sync-hardening
target: "Route PKI requests by parsed key-id structure, authenticate SyncProjectPolicy before key derivation, move PBKDF2 and SQLite work off the event loop, and unify credential errors"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - services/shield/src/contextunity/shield/service/handlers/pki_bootstrap.py
  - services/shield/src/contextunity/shield/service/handlers/pki_policy.py
  - services/shield/src/contextunity/shield/service/handlers/pki.py
  - services/shield/src/contextunity/shield/db/sqlite_access.py
  - services/shield/tests/test_pki.py
  - services/shield/src/contextunity/shield/service/handlers/pki_session.py
  - services/shield/src/contextunity/shield/db/pki.py
  - services/shield/src/contextunity/shield/db/policy.py
status: planned
invariants:
  - "INV-SHIELD-PKI-SAFE-ROUTING"
acceptance_criteria:
  - "S5 (pki_bootstrap.py:68 '\"hmac\" not in token_kid'): GIVEN a project named hmac-reports WHEN its Ed25519 kid is routed THEN it reaches the Ed25519 path."
  - "S6 (unauthenticated SyncProjectPolicy, sync PBKDF2 on the loop, distinguishable errors; blocking SQLite in async): GIVEN an unauthenticated SyncProjectPolicy call WHEN received THEN it is rejected before any PBKDF2 work; unknown-project and bad-credential failures return the same status and message; PBKDF2 and SQLite calls do not block concurrent RPCs."
```

### task: secret-store-atomicity-and-admin-input

```yaml
task_ref: secret-store-atomicity-and-admin-input
target: "Make SQLite secret put and rotate atomic, offload sync SQLite secret operations off the Shield event loop (AUD-002 U2-040), remove secret value previews from Shield handler logs (Shield side of cross-package U2-001), enforce minimum strength for HMAC resets, and read admin tokens and secrets from files or stdin"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py
  - services/shield/src/contextunity/shield/service/handlers/secrets.py
  - services/shield/src/contextunity/shield/cli.py
  - services/shield/src/contextunity/shield/admin.py
  - services/shield/tests/test_secrets_sqlite.py
  - services/shield/tests/test_cli.py
  - services/shield/src/contextunity/shield/db/pki.py
  - services/shield/tests/test_cli_create_forge.py
  - services/shield/src/contextunity/shield/service/shield_service.py
  - tests/integration_inproc/shield/test_secrets_inproc.py
  - tests/integration_inproc/shield/test_pki_handler_inproc.py
  - infrastructure/ansible/playbooks/register_tenant.yml
  - infrastructure/ansible/tests/test_security_deployment.py
status: planned
invariants:
  - "INV-SHIELD-STORE-ATOMIC"
acceptance_criteria:
  - "S7 + AUD-002 U2-040 (secrets/sqlite_store.py put/rotate not atomic and sync sqlite3 inside async def): GIVEN a failure between the write and version invalidation or a concurrent writer holding SQLite lock WHEN put or rotate runs THEN the store commits atomically on a worker thread with 0 hits on AUDIT-SHIELD-NO-SYNC-SQLITE-IN-ASYNC."
  - "AUD-002 U2-001 (handlers/secrets.py logs safe_log_value(value)): GIVEN put_secret WHEN invoked THEN only path, tenant, and value length are logged with 0 hits on ARCH-SHIELD-NO-SECRET-VALUE-IN-LOG."
  - "S8 (reset_hmac accepts a 1-character secret; admin tokens on argv): GIVEN reset_hmac with a secret below the minimum length or entropy WHEN invoked THEN it is rejected; admin commands take tokens and secrets from a file or stdin only."
```

### task: master-key-purpose-separation

```yaml
task_ref: master-key-purpose-separation
target: "Derive per-purpose keys from SHIELD_MASTER_KEY with HKDF and purpose labels, and keep trace-artifact ciphertext readable across secret-store key rotation"
contract_revision: 1
depends_on:
  - secret-store-atomicity-and-admin-input
tags: [default]
scope:
  - services/shield/src/contextunity/shield/key_derivation.py
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py
  - services/shield/src/contextunity/shield/trace_artifact_protector.py
  - services/shield/src/contextunity/shield/config.py
  - services/shield/tests/test_master_key_rotation.py
  - services/shield/src/contextunity/shield/db/core.py
  - services/shield/src/contextunity/shield/secrets/factory.py
  - services/shield/src/contextunity/shield/admin.py
  - services/shield/src/contextunity/shield/cli.py
  - services/shield/tests/test_trace_artifact_protector.py
  - services/shield/tests/test_master_key_guard.py
  - tests/integration_inproc/conftest.py
status: planned
invariants:
  - "INV-SHIELD-PURPOSE-KEYS"
acceptance_criteria:
  - "S3 (single SHIELD_MASTER_KEY for all purposes, no HKDF; trace artifacts cannot survive rotation): GIVEN trace artifacts protected before a secret-store key rotation WHEN read after rotation THEN they decrypt; secret-store and trace-artifact keys differ and are derived with HKDF from the master key with distinct labels."
  - "GIVEN existing ciphertext written under the undifferentiated master key WHEN the derived scheme is enabled THEN a one-time re-encryption path migrates it, and reading legacy ciphertext after migration fails closed."
```

### task: rpc-error-status-and-dead-module-removal

```yaml
task_ref: rpc-error-status-and-dead-module-removal
target: "Return gRPC status codes instead of in-band error payloads, delete Shield modules with no request-path caller, remove inert config fields, fix the GetStats version, and correct the stale shield.proto Encrypt/Decrypt comment"
contract_revision: 1
depends_on:
  - scan-input-bounds-and-severity-policy
  - pki-bootstrap-and-policy-sync-hardening
  - master-key-purpose-separation
tags: [default]
scope:
  - services/shield/src/contextunity/shield/
  - services/shield/AGENTS.md
  - packages/core/protos/shield.proto
  - services/shield/tests/
  - packages/core/src/contextunity/core/grpc_error_classification.py
  - packages/core/tests/test_faults.py
  - services/router/src/contextunity/router/service/shield_client.py
  - tests/integration/shield/test_telemetry_process.py
  - tests/integration_inproc/conftest.py
  - tests/integration_inproc/test_auth_stage_b_e2e.py
  - packages/core/src/contextunity/core/shield_pb2_grpc.py
  - packages/core/src/contextunity/core/shield_pb2_grpc.pyi
  - services/shield/.mise.toml
  - tests/integration_inproc/test_shield_public_rpc_inproc.py
  - tests/integration_inproc/shield/
status: planned
invariants:
  - "INV-SHIELD-STATUS-CODES"
acceptance_criteria:
  - "S10 (in-band {'error': ...} with OK status for not_found and permission_denied): GIVEN a missing resource or a denied caller WHEN any Shield RPC handles it THEN the client receives NOT_FOUND or PERMISSION_DENIED and no OK response carries an error field."
  - "S9 (dead modules policy.py, delegation.py, middleware.py, compliance*.py, telemetry.py, tls.py; inert config fields; services/shield/AGENTS.md advertises Policy Engine and Delegation that are not on the request path): GIVEN code_map_impact proving no request-path caller WHEN cleanup runs THEN those modules, their __init__ exports, and their tests are deleted, inert config fields are removed, and services/shield/AGENTS.md lists only live components. audit.py is replaced by S-001 and signing/kms.py is decided by S-002."
  - "X5 (Shield GetStats reports version '0.4.0'): GIVEN GetStats WHEN called THEN it reports the installed package version."
  - "D10 (stale shield.proto comment for Encrypt/Decrypt): GIVEN shield.proto WHEN read THEN the Encrypt/Decrypt comments describe the live behavior."
```
