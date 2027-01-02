---
id: S-003
title: 'Shield Service Hardening: Bounded Scans, PKI Bootstrap and Policy-Sync Safety, Atomic Secret Store, Purpose-Derived Keys, and Dead-Module Removal'
doc_type: contract
status: completed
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
closure:
  status: completed
  closed_at: 2027-01-02T10:32:53.210Z
  target_base: main
  target_base_commit: 80cb79ea60d38b2bf7b076e9c36410eb78b84aed
  task_receipts:
    master-key-purpose-separation:
      run_id: S-003-20270101223052-3510329-1
      node_cursor: root:master-key-purpose-separation.deliver
      gate_id: deliver
      worker_id: s003-deliver-keys
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 472f1515cb4791625e6743d530cf416dd8d14b34
      committed_oid: 246f2d7622f5014a7907c89b827160c1fb80ba57
      accepted_at: 2027-01-02T02:10:19.914Z
      rollup:
        verified_invariants:
          applicable:
          - INV-SHIELD-PURPOSE-KEYS
          verified: []
    pki-bootstrap-and-policy-sync-hardening:
      run_id: S-003-20270101223052-3510329-1
      node_cursor: root:pki-bootstrap-and-policy-sync-hardening.deliver
      gate_id: deliver
      worker_id: s003-deliver-pki
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 05213fa276e33062228933ec9d5f361cf493ce48
      committed_oid: 1ac03a8c92ea61407f56b992ababb94c679d9df1
      accepted_at: 2027-01-02T02:46:39.655Z
      rollup:
        verified_invariants:
          applicable:
          - INV-SHIELD-PKI-SAFE-ROUTING
          verified: []
    rpc-error-status-and-dead-module-removal:
      run_id: S-003-20270101223052-3510329-1
      node_cursor: root:rpc-error-status-and-dead-module-removal.deliver
      gate_id: deliver
      worker_id: s003-deliver-rpc
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 1b2c94d6e5e905b0f960507b0d58446ed4573418
      committed_oid: f1785c9117460065b5195702705202a45467cbfa
      accepted_at: 2027-01-02T07:13:48.579Z
      rollup:
        verified_invariants:
          applicable:
          - INV-SHIELD-STATUS-CODES
          verified: []
    scan-input-bounds-and-severity-policy:
      run_id: S-003-20270101223052-3510329-1
      node_cursor: root:scan-input-bounds-and-severity-policy.deliver
      gate_id: deliver
      worker_id: s003-deliver-scan
      claim_revision: 1
      contract_revision: 1
      candidate_tree: dd32191eb04fe0e0c1022936b00c70c12939c150
      committed_oid: fff3cc1ad2204044befd24491579f752fb23ecc1
      accepted_at: 2027-01-02T00:19:41.399Z
      rollup:
        verified_invariants:
          applicable:
          - INV-SHIELD-SCAN-BOUNDED
          verified: []
    secret-store-atomicity-and-admin-input:
      run_id: S-003-20270101223052-3510329-1
      node_cursor: root:secret-store-atomicity-and-admin-input.deliver
      gate_id: deliver
      worker_id: s003-deliver-secrets
      claim_revision: 1
      contract_revision: 1
      candidate_tree: ef278db3656af364ce5010034b284b603f193d76
      committed_oid: 15fc2a050bcb389f1bbda313a75ba5065d30f313
      accepted_at: 2027-01-02T01:08:38.789Z
      rollup:
        verified_invariants:
          applicable:
          - INV-SHIELD-STORE-ATOMIC
          verified: []
  rollup:
    verified_invariants:
      applicable:
      - INV-SHIELD-SCAN-BOUNDED
      - INV-SHIELD-PKI-SAFE-ROUTING
      - INV-SHIELD-STORE-ATOMIC
      - INV-SHIELD-PURPOSE-KEYS
      - INV-SHIELD-STATUS-CODES
      verified: []
    decisions:
    - |-
      S-003 Architectural Blueprint Decisions (C1/C7 verified intact on HEAD 80cb79ea; P-001/P-309 landed):
      1. Scan bounds & severity policy (Task 1, S4 + AUD-002 U2-101): Enforce pre-normalization input length cap and configurable block_threshold (default HIGH, reporting lower-severity flags without blocking) in firewall/shield.py; linearize backtracking patterns across firewall/validators.py, firewall/rag.py (replacing backreference repetition with linear scan), and firewall/rules/pii.yaml (iban nested quantifier); fail closed in firewall/pii.py via contextunity.core.parsing.yaml_load and startup Presidio dependency validation (0 hits on AUDIT-PARSING-YAML-SAFE-LOAD-SINGLE-OWNER and syntax.swallowed_error); offload ShieldService.Scan via asyncio.to_thread in service/shield_service.py (extended scope, disjoint from Wave 1 siblings).
      2. PKI routing & policy sync (Task 2, S5 + S6): Replace substring kid check in pki_bootstrap.py with structural colon-split BootstrapKeyKind enum parser (HMAC vs Ed25519 session) enforcing exact project_id prefix; authenticate SyncProjectPolicy bearer structurally before DB/PBKDF2 work, collapse unknown-project and bad-credential failures into one indistinguishable unauthenticated error, offload all SQLite/PBKDF2/Fernet operations across pki_policy.py, pki_bootstrap.py, and pki_session.py (extended scope) via typed db/sqlite_access.py thread-offload seam; decompose pki_bootstrap.py (CC 21-> <=20) and pki_policy.py (CC 23-> <=20).
      3. Atomic secret store & admin inputs (Task 3, S7 + U2-040 + U2-001 Shield half + S8): Refactor SqliteSecretStore put/rotate into single immediate-locking SQLite transactions and offload all 5 async store methods via asyncio.to_thread (0 hits on AUDIT-SHIELD-NO-SYNC-SQLITE-IN-ASYNC) plus contextunity.core.parsing.json_loads (0 hits on AUDIT-PARSING-JSON-LOADS-SINGLE-OWNER); remove safe_log_value(value) from service/handlers/secrets.py logging metadata+length only (0 hits on ARCH-SHIELD-NO-SECRET-VALUE-IN-LOG); enforce minimum length (>=32) and entropy on custom HMAC secrets in canonical owner db/pki.py (extended scope); replace direct argv secret/token inputs in cli.py with file/stdin-only SecretInputSource enum and decompose project_policy (CC 53-> <=20).
      4. Master-key purpose separation (Task 4, S3): Introduce canonical key_derivation.py owning closed KeyPurpose StrEnum (SECRET_STORE, TRACE_ARTIFACT, SESSION_MATERIAL) and versioned HKDF-SHA256 derivation for Fernet and TraceArtifactProtector HMAC digest keys (epoch shield-trace-artifact-v{n}); wire SqliteSecretStore, TraceArtifactProtector, ShieldDBCore (db/core.py extended scope), ShieldConfig per-purpose key versions, and atomic admin.py/cli.py rotation + one-time legacy undifferentiated master-key migration (zero runtime legacy fallback; fail-closed post-migration; burn down rotate_master_key_db CC 46-> <=20 and 2 swallowed_error hits).
      5. RPC gRPC status codes, dead-module removal, GetStats, shield.proto (Task 5, S10 + S9 + U2-119 + X5 + D10): Split into 2 ordered disjoint subtasks: (a) dead-module-and-inert-config-removal deleting 9 retired modules (policy, delegation, middleware, compliance*, telemetry, tls), 5 unit tests + telemetry integration test, inert ShieldConfig fields (keeping SecretBackendType.POSTGRES/VAULT, shield_secret_dsn, audit.py for S-001 and signing/kms.py for S-002), server.py inert log, and updating services/shield/AGENTS.md with live ownership map; (b) rpc-status-codes-stats-and-proto adding typed ShieldUnauthenticatedError/ShieldUnavailableError, removing ShieldTLSError, replacing all in-band {"error": ...} OK payloads and direct context.abort under @grpc_error_handler with typed ContextUnityError subclasses (0 hits on ARCH-GRPC-NO-ABORT-UNDER-ERROR-HANDLER), reporting importlib.metadata version in GetStats, wiring ShieldConfig scan knobs/purpose versions in ShieldService, and correcting shield.proto Encrypt/Decrypt comments.
      6. AUD-002 triage: Adopted all 3 active S-003 findings (U2-101, U2-040, U2-119) plus Shield half of U2-001. Explicitly kept in backlog (planned, cross-package/out-of-scope): U2-001 core logging, U2-002, U2-005, U2-016, U2-018, U2-019, U2-021, U2-024 (S-001), U2-064 (core decorator), U2-065, U2-070 (non-Shield codes), U2-071, U2-072, U2-073, U2-080, U2-082 (non-Shield), U2-090 (S-001). See paired @coordinator blockers post for 5 cross-root owner amendments required for pre-push/basedpyright parity.
    - 'Coordinator answer to #331: the five cross-root consumer surfaces are admitted to S-003 as mechanical consequences of existing S3/S4/S8/S9/S10 criteria; checked disjoint from the owners of concurrent specs P-310, B-001 and F-003. Limits: packages/core grpc_error_classification.py + test_faults.py only add Shield code->status rows (no grpc_errors decorator change, U2-064 stays out); router shield_client.py only translates NOT_FOUND to the existing not_found outcome; tests/integration and tests/integration_inproc only adapt to the new contract without weakening assertions; register_tenant.yml + its test move the HMAC secret off argv to stdin/file. The owners: amendment is committed on run/wave0-s003 by the coordinator after blueprint review submits, before any task claim; each task then gets these paths through acdd extend-scope.'
    - 'Coordinator ownership and ordering for findings #370 and #371 (design stays with each rearchitect gate): integration order is scan-input-bounds-and-severity-policy, then secret-store-atomicity-and-admin-input, then pki-bootstrap-and-policy-sync-hardening. (a) secret-store may plan the live PutSecret path in service/shield_service.py and its RPC test; its builder edits that file only after the scan task is integrated and the worktree is rebased. (b) pki may plan db/pki.py and db/policy.py (durable fencing, single-snapshot signing reads, connection cleanup, one project-id validator); its builder edits them only after secret-store is integrated and the worktree is rebased. reset_hmac strength and its connection cleanup in db/pki.py stay with secret-store. List exact extra paths in the rearchitect proof; the coordinator admits them in the spec task scopes, because acdd extend-scope refuses paths reserved by the final task. Keep both solutions minimal: no new subsystem.'
    - |-
      @coordinator Rearchitect seam correction for secret-store-atomicity-and-admin-input (closing #370 and #372 reset_hmac assignment; no new subsystem; net prod LOC drops ~+144 -> ~+119 / 420):

      1. Exact extra paths to admit in spec task scope (strictly 2 files; builder edits after scan-input-bounds-and-severity-policy integrates and this worktree rebases per #372):
      - services/shield/src/contextunity/shield/service/shield_service.py
      - tests/integration_inproc/shield/test_secrets_inproc.py
      (Read-only verification without edits: services/shield/tests/test_secret_facade_authorization.py.)

      2. Live single owner for PutSecret & metadata-only logging (#370 High #1, AUD-002 U2-001, INV-SINGLE-OWNER, delivery-readiness):
      - services/shield/src/contextunity/shield/service/handlers/secrets.py (SecretsHandler.put_secret): accept optional keyword-only `*, tenant_id: str | None = None` (`resolved_tenant = tenant_id if tenant_id is not None else get_str(payload, "tenant_id")`). Preserve exact ShieldService.PutSecret validation order and error shape: check `if not path or not value: return protobuf_response({"error": "validation", "message": "Missing 'path' or 'value'"})` before `tags = require_str_dict(payload, "tags")`, then `validate_secret_path(path)`, `require_secret_access(path, resolved_tenant, operation="write")`, single metadata-only log `logger.info("PutSecret path=%s tenant=%s by=%s value_len=%d", path, resolved_tenant, created_by, len(value))` (inside service/handlers/**, guarded by ARCH-SHIELD-NO-SECRET-VALUE-IN-LOG), then `await self._backend.put(...)`.
      - services/shield/src/contextunity/shield/service/shield_service.py (ShieldService.PutSecret): keep canonical tenant resolution first (`payload_tenant = get_str(payload, "tenant_id") or None; tenant_id = await _resolve_tenant_id(context, payload_tenant)`) to preserve auth/tenant ordering before missing-field checks, then `return await self.secrets.put_secret(request, tenant_id=tenant_id)`. Remove the now-unused `require_str_dict` import (line 25). Do NOT alter GetSecret/ListSecrets/RotateSecret (owned by S-001:live-secret-auth-parity and Wave 3 S10).
      - Live RPC logging test: remove the direct `SecretsHandler(store).put_secret` unit test (and its unused imports/fixture) from `services/shield/tests/test_secrets_sqlite.py` (which caused phantom_tested), and add a parametrized live registered-RPC test in `tests/integration_inproc/shield/test_secrets_inproc.py` calling `PutSecret` through the registered grpc.aio server (`shield.put_secret_raw` with verified bearer token over bare password, base64 key, and hyphenated API key), asserting `caplog` on `contextunity.shield` emits `PutSecret path=... tenant=... by=... value_len=<N>` with zero 4-char value fragments, plus `GetSecret` readback. Run `services/shield/tests/test_secret_facade_authorization.py` in verify to confirm zero regression on facade auth/validation order.

      3. Exact credential preservation in CLI _read_credential (#370 High #2, S8):
      - services/shield/src/contextunity/shield/cli.py (_read_credential, line 84): strip at most ONE trailing line terminator (`raw[:-2]` for `\r\n`, `raw[:-1]` for `\n`, else `raw`) instead of `raw.strip()`. Keep empty/whitespace-only rejection (`if not credential or not credential.strip(): _fail(f"{option} input is empty.")`) and printable-ASCII single-line validation (`if not (credential.isascii() and credential.isprintable()): _fail(f"{option} input must be a single line of printable ASCII.")`). Preserves exact leading/trailing printable spaces across project-create, project-reset-hmac, create-forge, and admin-token inputs (verified grpc accepts ASCII space 0x20 in metadata without error/echo while rejecting `\t`/`\n`), while failing closed on empty, whitespace-only, trailing blank line (`\n\n`), multi-line, tabs/control chars, and non-ASCII without credential disclosure.

      4. Proof gap for project-create custom HMAC persistence & exactness (#370 Medium #3, S8):
      - services/shield/tests/test_cli.py: extend `TestProjectCreate` with a parametrized file/stdin matrix including strong printable secrets with leading/trailing spaces and `\n`, `\r\n`, or bare terminators, reading decrypted durable state from `ShieldDB` (`fetch_project_key_blobs` + `decrypt_hmac_secret_text`) to assert exact equality with the supplied secret. Also verify exact edge-space readback on `project-reset-hmac` / admin-token forwarding and preserve rejection cases (including `\n\n` and `\t`) without disclosure.

      5. reset_hmac connection cleanup in db/pki.py (#372 / #371):
      - services/shield/src/contextunity/shield/db/pki.py (ShieldDBPKIMixin.reset_hmac): wrap DB work in `with closing(self._conn()) as conn, conn:` (same stdlib pattern as `SqliteSecretStore._write_transaction`) so every outcome rolls back on error and unconditionally closes the connection. Do NOT touch other db/pki.py methods or `_validate_project_id` (owned by pki-bootstrap-and-policy-sync-hardening per #372). Add a failure-cleanup test in `services/shield/tests/test_secrets_sqlite.py` proving an injected `sqlite3.OperationalError` during `reset_hmac` propagates and closes the real connection.

      6. Build verification & self-mutations required before submit:
      - Kill mutants: (a) logging `value[:4]` in `handlers/secrets.py` killed by `test_secrets_inproc.py`; (b) reverting `_read_credential` to `raw.strip()` killed by `TestProjectCreate`; (c) replacing `hmac_secret=hmac_secret` with `generate_hmac_secret(urlsafe=True)` at `cli.py:199` killed by `TestProjectCreate`; (d) omitting connection close on error in `db/pki.py:reset_hmac` killed by `test_secrets_sqlite.py`.
      - Confirm 0 hits on AUDIT-SHIELD-NO-SYNC-SQLITE-IN-ASYNC, AUDIT-PARSING-JSON-LOADS-SINGLE-OWNER (Shield), and ARCH-SHIELD-NO-SECRET-VALUE-IN-LOG, and 0 phantom_tested on SecretsHandler.put_secret.
    - 'Amends #372 (a) only: secret-store may edit service/shield_service.py now, limited to ShieldService.PutSecret and its now-unused import, because the scan task edits only ShieldService.Scan in that file. No rebase is needed before its build; the delivered branches are rebased at integration. Both paths named in #375 are admitted in the spec task scope. #372 (b) is unchanged: pki edits db/pki.py and db/policy.py only after secret-store is integrated.'
    - |-
      @coordinator Rearchitect decision for `pki-bootstrap-and-policy-sync-hardening` (remediating impl_review findings #371 under coordinator decision #372; no new subsystem, ~139/320 net prod LOC — no budget override needed):

      1. Exact extra paths to admit in spec task scope (builder edits `db/pki.py` and `db/policy.py` ONLY after `secret-store-atomicity-and-admin-input` integrates and this worktree is rebased onto `run/wave0-s003`):
         - `services/shield/src/contextunity/shield/db/pki.py`
         - `services/shield/src/contextunity/shield/db/policy.py`
         (No edits to `db/core.py`, `db/models.py`, `db/__init__.py`, `reset_hmac` in `db/pki.py`, or external/integration test files.)

      2. Minimal seam corrections (closing all 3 findings in #371):
         - Finding 1a — Durable attenuation fencing (`db/policy.py` + `service/handlers/pki_policy.py`):
           * Define closed `PolicyCeilingField(StrEnum)` (`PERMISSIONS = "permissions"`, `TENANTS = "tenants"`) and canonical `RESERVED_PERMISSION_PREFIXES` in `db/policy.py`; import both in `pki_policy.py` (deleting `_CeilingField`, `_RESERVED_PERMISSION_PREFIXES`, `_widening_entries`, and `_narrow_policy` from `pki_policy.py`).
           * Add `ShieldDBPolicyMixin.narrow_policy(project_id, field, requested) -> ProjectPolicy | tuple[str, ...]` executing ceiling read, widening check (preserving `project_id` in tenant ceiling and failing closed on corrupted rows), and single-column `UPDATE` + read-back inside ONE `BEGIN IMMEDIATE` transaction (`conn.rollback()` on widening/error, `finally: conn.close()`); raise `ShieldNotFoundError` when no policy row exists and no entry widens the empty/self ceiling.
           * Extract cohesive private helpers inside `db/policy.py` (policy row select/parse, entry normalization, reserved-prefix check, permission-delta application) shared across `get_policy`, `narrow_policy`, and `update_policy`, burning down `update_policy` CC from 30 to <= 20 while preserving operator corrupted-row overwrite semantics on full replacements (`only_permissions` / `only_tenants`).
         - Finding 1b — Single-snapshot signing read & atomic key rotation (`db/pki.py` + `service/handlers/pki_session.py`):
           * Add immutable `ProjectSigningKey(private_key, kid)` (`@dataclass(frozen=True, slots=True)`) and `ShieldDBPKIMixin.get_signing_key(project_id) -> ProjectSigningKey | None` in `db/pki.py`, reading `kid, private_key_encrypted` in ONE `SELECT` statement on one connection (`finally: conn.close()` before key decryption). Delegate `get_private_key` to `get_signing_key` (preserving all existing callers and eliminating duplicate SQL/cleanup).
           * Wrap `ShieldDBPKIMixin.rotate_key` in `BEGIN IMMEDIATE` with `except Exception: conn.rollback(); raise` and `finally: conn.close()`, serializing concurrent RPC + local CLI (`cli.py:143`) rotations monotonically.
           * Update `pki_session.py:_issuance_material` to call `db.get_signing_key(project_id)` + `db.get_policy(project_id)` via `run_blocking` (lock-free read path).
         - Finding 1c — Non-starving event-loop write serialization (`db/sqlite_access.py` + `service/handlers/pki_policy.py`):
           * Replace process-wide `threading.Lock` (`_exclusive_lock`) in `sqlite_access.py:run_exclusive` with a per-event-loop `asyncio.Lock` (`WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock]`) acquired BEFORE `await asyncio.to_thread(...)`. Queued write RPCs wait on the event loop (0 worker threads occupied) while durable cross-process atomicity is enforced by SQLite `BEGIN IMMEDIATE`.
           * Route PKI SQLite write RPCs (`narrow_policy`, `rotate_key`, `reset_hmac`) through `run_exclusive`; keep all read RPCs (`_authenticate`, `_admin_credential_matches`, `get_public_key`, `get_policy`, `_issuance_material`) on `run_blocking` so concurrent `SELECT`s complete alongside `RESERVED` writers without worker starvation.
         - Finding 2 — SQLite error-path connection cleanup (`db/pki.py` + `db/policy.py`):
           * Guarantee `finally: conn.close()` on every outcome in `get_public_key`, `get_signing_key` (and delegated `get_private_key`), `rotate_key` (with rollback), `get_policy`, and `narrow_policy` (with rollback), keeping exception propagation intact.
           * Do NOT modify `db/pki.py:reset_hmac` (`secret-store` owns its strength check and connection cleanup per #372).
         - Finding 3 — Single project-ID grammar owner (`db/pki.py` + `service/handlers/pki_policy.py`):
           * Switch `db/pki.py:_PROJECT_ID_RE` validation from `.match` (which allowed trailing `\n` via `$`) to `.fullmatch`, expose `is_valid_project_id(project_id: str) -> bool`, and delegate `_validate_project_id` to it.
           * Delete `_ADMIN_TOKEN_RE` in `pki_policy.py`; validate `shield-admin:{project_id}:{secret}` structurally before any DB/PBKDF2 work via exact 3-part `:` split, prefix `"shield-admin"`, `is_valid_project_id(project_id)`, and non-empty non-whitespace secret.

      3. Rejected alternatives:
         - Deleting `run_exclusive` and using only `run_blocking` + SQLite `BEGIN IMMEDIATE`: steelman — removes lock state completely; killer evidence — in a 2-worker executor, a gated policy write plus a second queued policy write still occupy both worker threads inside SQLite `busy_timeout`, starving an unrelated `GetProjectPublicKey` RPC; revisit_when — Shield moves off SQLite single-writer storage.
         - Adding `attenuate_only: bool` to `update_policy`: steelman — single method name; killer evidence — passes a boolean flag across trust boundaries (operator vs project-admin) and worsens `update_policy` CC=30 > 20; revisit_when — policy updates use an explicit typed command enum.
         - Cross-mixin `LEFT JOIN` in `db/__init__.py` for issuance snapshot: steelman — one fewer SELECT per issuance; killer evidence — widens scope to `db/__init__.py` and couples `ShieldDBPKIMixin` to `ShieldDBPolicyMixin`, whereas `get_signing_key` already prevents torn key/kid signatures in 1 SELECT; revisit_when — key and policy rows become co-mutated by a single operation.

      4. Required verification & mutation proofs in `services/shield/tests/test_pki.py` (preserving existing S5/S6 proofs, zero wall-clock upper bounds):
         - Direct-operator attenuation proof (two `ShieldDB` handles on same SQLite file): prove `narrow_policy` holds a cross-connection SQLite write lock across read and update (`BEGIN IMMEDIATE` probe with `timeout=0` raises `OperationalError`), and prove an operator removing a tenant via `operator_db.update_policy` is never overwritten/restored by concurrent `SyncProjectPolicy` in either ordering.
         - Direct-operator rotation proof (two `ShieldDB` handles): trigger `operator_db.rotate_key` after the first connection closes during `IssueSessionToken` and verify the issued token verifies against its own `kid`'s public key (kills split `get_private_key` + `get_public_key` mutations).
         - Two-worker `ThreadPoolExecutor(max_workers=2)` non-starvation proof: gate one `SyncProjectPolicy` write inside DB read, queue a second `SyncProjectPolicy` write behind it, and verify an unrelated `GetProjectPublicKey` RPC for another project completes while the first write stays gated.
         - Real SQLite failure cleanup matrix (`BEGIN EXCLUSIVE` blocker + `PRAGMA busy_timeout = 0` on the action connection): verify `sqlite3.OperationalError` propagates AND every opened real `sqlite3.Connection` is closed (`ProgrammingError` on `SELECT 1`) across `GetProjectPublicKey`, `SyncProjectPolicy` (`view_policy`, `set_tenants`, `set_permissions`), `IssueSessionToken`, and `RotateProjectKey`.
         - Project-ID parity matrix rows: reject trailing newline (`"valid-proj\n"`) in both `create_project` and `SyncProjectPolicy` admin bearer (plus whitespace in bearer secret), with 0 DB opens and 0 PBKDF2 calls.
         - Preserve Wave 1 `ShieldResponseFactory` seam (Wave 3 S10 converts error payloads to gRPC status codes) and verify `basedpyright --warnings`, `ruff check`, `acdd lint` (0 errors, `update_policy` CC <= 20), and `test_pki.py` + `test_cross_tenant_policy.py` + `test_pki_handler_inproc.py` green after rebase onto `secret-store`.
    - |-
      Rearchitect seam correction for `scan-input-bounds-and-severity-policy` (closing both #388 findings within existing admitted scope; zero extra paths, ~+117/300 net prod LOC, no budget override, no new module/subsystem, zero edits to `service/shield_service.py` preserving #378 disjointness):

      1. Diagnosis:
         - Finding 1 (High, `shield.py:138`, `INV-SHIELD-SCAN-BOUNDED` + pre-task `Single budget owner` rule): `Shield.check` checks `len(normalized)` only after `normalize_for_scan` completes all lossy folds (`_ZERO_WIDTH`, `_CONFUSABLE_TABLE`, `_SPACED_LETTERS`, `_WHITESPACE`). Compensating expansion+contraction inputs (e.g. `"\ufb01\u200b"` at `cap=2`: raw 2 -> NFKC 3 -> post-fold 2; or `"\ufdfa"*5555 + "\u200b"*94445` at `cap=100_000`: raw 100k -> NFKC 194,435 -> post-fold 99,990) exceed the contracted post-NFKC cap, run all 4 lossy passes over the oversized buffer, and still pass.
         - Finding 2 (Medium, `test_firewall_evasion.py:48`, `TESTS.md` mutation proof): `test_normalize_keeps_canonical_nfkc` has no `combining(char) == 1` mark between distinct starters, allowing `normalize.py:111` mutation `combining(char) > 0` -> `combining(char) >= 2` to survive while moving `ccc=1` marks past subsequent starters.

      2. Minimal seam correction (4 already-admitted files only):
         - `services/shield/src/contextunity/shield/firewall/normalize.py`:
           * Add optional keyword-only `check_nfkc_length: Callable[[int], None] | None = None` (`from collections.abc import Callable`) to `normalize_for_scan(text: str, *, check_nfkc_length: Callable[[int], None] | None = None) -> str`.
           * Immediately after `text = _nfkc(text)` and strictly before `text = text.translate(_ZERO_WIDTH)` (and all subsequent lossy folds), execute `if check_nfkc_length is not None: check_nfkc_length(len(text))`.
           * Keep `_nfkc` unchanged (canonical NFKC + O(n) combining-mark ordering) and keep `normalize_for_scan` as the single exported entrypoint (`__all__ = ["normalize_for_scan"]`) with zero budget/exception ownership inside `normalize.py`.
         - `services/shield/src/contextunity/shield/firewall/shield.py`:
           * Keep `Shield` as the single budget owner (raw length cap before `normalize_for_scan` unchanged).
           * Compute `nfkc_limit = self._max_input_chars + (1 if context else 0)` (exact equivalent of `len(NFKC(user_input)) + len(NFKC(context)) <= self._max_input_chars`, since `"\n"` is joined iff `bool(context)` and never expands or composes under NFKC; preserves exact raw cap and separator allowance without falsely rejecting `raw < cap` context inputs expanding to exact `cap`).
           * Pass `check_nfkc_length` callback to `normalize_for_scan(full_text, check_nfkc_length=...)` raising `ShieldValidationError(f"Normalized scan input exceeds {self._max_input_chars} characters")` when `nfkc_length > nfkc_limit`, and remove the obsolete post-fold `len(normalized)` check (all steps after `_nfkc` are length-non-increasing).
         - `services/shield/tests/firewall/test_shield.py`:
           * Import `Callable` from `collections.abc` and update `recording_normalize` in `TestShield.test_input_size_cap` to accept and forward `*, check_nfkc_length: Callable[[int], None] | None = None` (zero `Any`/`cast`).
           * Add two rows to `TestShield.test_input_size_cap`:
             - `(2, "\ufb01\u200b", "", False, True)` (`id="nfkc-expansion-before-fold"`): proves post-NFKC budget enforcement before lossy folds and kills unconditional `+1` cap slack when `context=""`.
             - `(3, "\ufb01", "a", True, True)` (`id="combined-nfkc-at-cap"`): proves exact separator allowance for combined input expanding to `cap`.
         - `services/shield/tests/firewall/test_firewall_evasion.py`:
           * Add one combining-class-1 row `"a\u0334b"` (`id="combining-class-1"`, `U+0334` `ccc=1` between distinct starters) to `test_normalize_keeps_canonical_nfkc` (no new test function).

      3. Rejected alternatives:
         - Splitting `normalize_for_scan` into `normalize_nfkc` + `fold_for_scan` called directly by `Shield.check`: steelman — direct sequential calls without a callback; killer evidence — `Shield.check` is the sole production caller of `normalize_for_scan`, so bypassing it triggers `dead_tails.phantom_tested` (`INV-NO-DEAD-CODE-SHIMS`), while deleting `normalize_for_scan` breaks `__all__` and 6 existing tests in `test_firewall_evasion.py` without contract authority; revisit_when — a second production caller requires standalone NFKC without scan folding.
         - Passing `max_nfkc_chars: int | None` into `normalize_for_scan`: steelman — avoids a callable parameter; killer evidence — splits budget enforcement across `shield.py` and `normalize.py` (violating `Single budget owner`) and couples `normalize.py` to `ShieldValidationError` or error translation; revisit_when — `normalize.py` owns a standalone bounded API.
         - Skipping `sorted()` on starter runs in `_nfkc`: steelman — avoids sorting `ccc=0` runs; killer evidence — under a `combining(char) >= 2` mutant, `"a\u0334b"` would silently pass via short-run `NFC` while long `ccc=1` runs regress to ~60x quadratic DoS; keep `_nfkc` unchanged.

      4. Required build verification & self-mutations before submit:
         - Kill mutants (copy-aside + `sha256sum` restore): (a) move `check_nfkc_length` call below `_ZERO_WIDTH` translate in `normalize.py` -> killed by `test_input_size_cap[nfkc-expansion-before-fold]`; (b) omit `check_nfkc_length=...` in `shield.py` -> killed by `nfkc-expansion` & `nfkc-expansion-before-fold`; (c) unconditional `+1` or missing separator allowance in `nfkc_limit` -> killed by `nfkc-expansion-before-fold` / `combined-at-cap`; (d) `normalize.py:111` `combining(char) > 0` -> `>= 2` -> killed by `test_normalize_keeps_canonical_nfkc[combining-class-1]`; (e) raw cap moved after `normalize_for_scan` -> remains killed by `test_input_size_cap`.
         - Confirm `ruff check`, `basedpyright --project pyrightconfig.json --warnings`, focused firewall + Core faults pytest, `acdd delta`, `acdd lint --categories all` (0 errors, 0 new `phantom_tested` on `normalize_for_scan`), and `acdd verify` pass cleanly.
    - |-
      @coordinator Rearchitect round-2 seam correction for secret-store-atomicity-and-admin-input (closing #389; zero new scope paths, zero new subsystems, net prod LOC +105 -> ~+106 / 420):

      1. Scope & production invariants:
      - Touched files are strictly inside existing admitted scope: `services/shield/src/contextunity/shield/cli.py`, `services/shield/tests/test_cli.py`, and `tests/integration_inproc/shield/test_secrets_inproc.py`.
      - Do NOT modify `services/shield/src/contextunity/shield/service/handlers/secrets.py` (its production validation order is already correct per #389).

      2. Finding 1 — Identical raw-byte credential framing across file & stdin (`cli.py:70-92`, S8):
      - Root cause: `Path.read_text(encoding="utf-8")` applies universal newlines (silently turning lone `\r` into `\n`, which `.removesuffix("\n")` then strips and persists), whereas real POSIX `sys.stdin.read()` leaves `\r\n` untranslated (causing `isprintable()` to reject CRLF on piped stdin). `CliRunner` uses universal-newline `_NamedTextIOWrapper`, masking both.
      - Seam correction in `services/shield/src/contextunity/shield/cli.py:_read_credential`: read raw bytes identically from both sources (`sys.stdin.buffer.read()` for `SecretInputSource.STDIN`; `Path(location).read_bytes()` when `Path(location).is_file()`), decode strict UTF-8 (`raw = raw_bytes.decode("utf-8")`) inside the existing `except (OSError, UnicodeError)` handler, and remove at most ONE literal CRLF or LF terminator:
        `credential = raw[:-2] if raw.endswith("\r\n") else raw.removesuffix("\n")`
        (Never chain `.removesuffix("\r\n").removesuffix("\n")`, which strips `\n\r\n`.) Keep `if not credential.strip():` empty rejection and `if not (credential.isascii() and credential.isprintable()):` printable-ASCII check so edge spaces are preserved and lone `\r`, `\r\r\n`, `\n\n`, `\r\n\r\n`, `\n\r\n`, tabs, controls, and non-ASCII fail closed without disclosing input. (Verified `basedpyright --project pyrightconfig.json --warnings`: 0 errors, 0 warnings.)
      - Test seam in `services/shield/tests/test_cli.py` (respecting `services/shield/tests/AGENTS.md` line 9 — no Shield subprocess test under `services/shield/tests/`):
        * Upgrade `TestProjectCreate.test_supplied_hmac_secret_is_stored_exactly` to drive the real registered `contextshield` CLI entrypoint `app([...])` directly (`with pytest.raises(SystemExit) as exc:` + `capsys`), binding `sys.stdin` for `source == "stdin"` to `io.TextIOWrapper(io.BytesIO(raw_bytes), encoding="utf-8", newline="\n")` (verified empirically to reproduce the exact POSIX `sys.stdin.read()` CRLF failure that `CliRunner` masked) and writing exact `raw_bytes` to disk for `source == "file"`. Keep exact decrypted readback of edge-space secrets across `bare` (`b""`), `lf` (`b"\n"`), and `crlf` (`b"\r\n"`) for both `project-create` and `project-reset-hmac`.
        * Add lone-CR (`b"\r"`) parity rejection + non-mutation proof across both `file` and POSIX `stdin` through the same real `app([...])` entrypoint: `project-create` exits `1`, prints `"single line of printable ASCII"`, never echoes the secret, and leaves `db.fetch_project_key_blobs(...) is None`; `project-reset-hmac` on an existing project exits `1`, never echoes the secret, and leaves the stored decrypted HMAC secret unchanged.
        * Extend `TestCredentialInput.test_unusable_credential_content_is_rejected` (running under universal-newline `CliRunner`) with `(b"fixture-lone-cr\r", ...)`, `(b"fixture-cr-crlf\r\r\n", ...)`, `(b"fixture-double-crlf\r\n\r\n", ...)`, and `(b"fixture-lf-crlf\n\r\n", ...)` so any revert to universal-newline `sys.stdin.read()` or chained suffix stripping is also killed.
        * During build verification, run a one-shot live `.venv/bin/contextshield project-create` smoke check in a private `mktemp -d` DB over file and piped stdin for bare/LF/CRLF (exit 0 + exact readback) and lone-CR (exit 1 + no project + no echo).

      3. Finding 2 — Registered PutSecret validation precedence proof (`tests/integration_inproc/shield/test_secrets_inproc.py`):
      - Keep `test_put_secret_rejects_non_string_tags` intact and add one compact 2-row `@pytest.mark.parametrize` test `test_put_secret_checks_required_fields_before_tags_validation` (matching `-k "put_secret or public_secret_writes"`) calling registered `shield.put_secret_raw` with:
        * `missing-path`: `{"value": "secret", "tenant_id": _TENANT, "tags": {"keep": "yes", "drop": 1}}`
        * `missing-value`: `{"path": _PATH, "tenant_id": _TENANT, "tags": {"keep": "yes", "drop": 1}}`
      - Assert exact response `{"error": "validation", "message": "Missing 'path' or 'value'"}` AND non-mutation (`list_secrets(prefix="", tenant_id=_TENANT)["secrets"] == []`).

      4. Required builder self-mutations before submit (copy-aside + sha256sum restore):
      - (a) `cli.py`: `sys.stdin.buffer.read()` -> `sys.stdin.read()` + `removesuffix("\n")` -> KILLED by `TestProjectCreate` POSIX-stdin CRLF row (and `TestCredentialInput` lone-CR row).
      - (b) `cli.py`: `Path(location).read_bytes()` -> `Path(location).read_text(encoding="utf-8")` -> KILLED by `TestProjectCreate` file lone-CR row.
      - (c) `cli.py`: `raw[:-2] if raw.endswith("\r\n") else raw.removesuffix("\n")` -> `raw.removesuffix("\r\n").removesuffix("\n")` -> KILLED by `TestCredentialInput` `b"fixture-lf-crlf\n\r\n"`.
      - (d) `service/handlers/secrets.py:168`: move `tags = require_str_dict(payload, "tags")` above `if not path or not value:` -> KILLED by `tests/integration_inproc/shield/test_secrets_inproc.py -k "put_secret or public_secret_writes"`.
    - |-
      @coordinator Rearchitect round-3 seam correction for secret-store-atomicity-and-admin-input (closing #400; zero new scope paths, zero new subsystems, net prod LOC stays +106 / 420):

      1. Diagnosis (#400 High, INV-SHIELD-STORE-ATOMIC, S7):
      - Origin: pre-existing-missed (retained when put/rotate were consolidated into _write_version_sync).
      - Root cause (`services/shield/src/contextunity/shield/secrets/sqlite_store.py:281`): `if invalidate_previous and old_version > 0:` conflates version reporting (`old_version` reports 0 when the latest non-deleted version is expired, matching `get(version=0) is None`) with whether historical non-deleted rows exist to invalidate. When v1 is live and v2 is expired, `rotate(..., invalidate_previous=True)` commits v3 while skipping the invalidation `UPDATE`, leaving both v1 and v2 with `deleted_at IS NULL` so `get(version=1)` still returns v1.
      - Sibling/caller sweep: `EnvSecretStore` retains at most one in-memory entry per `(path, tenant_id)` (C1-protected, out of scope); `ShieldService.RotateSecret` and `SecretsHandler.rotate_secret` delegate directly to `SqliteSecretStore.rotate`; no other store method gates soft-deletion on `old_version`.

      2. Scope & untouched surfaces:
      - Strictly 2 already-admitted files: `services/shield/src/contextunity/shield/secrets/sqlite_store.py` and `services/shield/tests/test_secrets_sqlite.py`.
      - Do NOT edit `cli.py`, `db/pki.py`, `handlers/secrets.py`, `shield_service.py`, Ansible files, or integration tests (all verified green in #400).

      3. Minimal seam correction:
      - `services/shield/src/contextunity/shield/secrets/sqlite_store.py` (`SqliteSecretStore._write_version_sync`, line 281):
        * Decouple prior-version invalidation from `old_version` reporting: change `if invalidate_previous and old_version > 0:` to `if invalidate_previous:`.
        * Keep the single `UPDATE secrets SET deleted_at = ? WHERE path = ? AND tenant_id = ? AND version < ? AND deleted_at IS NULL` inside the same `BEGIN IMMEDIATE` `_write_transaction()`, so all earlier non-deleted versions for `(path, tenant_id)` (both live older versions like v1 and expired versions like v2) are soft-deleted atomically with the v3 insert, regardless of whether the latest prior version is expired.
        * Preserve `old_version` reporting (`0` without a live current version), monotonic `MAX(version) + 1` numbering across all rows (including deleted rows), and `put()` passing `invalidate_previous=False`. When no earlier non-deleted rows exist, the indexed `UPDATE` safely matches 0 rows without overwriting prior `deleted_at` timestamps.
      - `services/shield/tests/test_secrets_sqlite.py`:
        * Fold the expired-latest boundary into existing `test_rotate_invalidate_previous` as a 2-row `@pytest.mark.parametrize` contract matrix (`live-latest` and `expired-latest`; no standalone bug-fix test function):
          - `live-latest`: v1 live -> `rotate(..., invalidate_previous=True)` returns `(1, 2)`, latest is `"new"`, `get(version=1)` is `None`, raw DB confirms v1 soft-deleted and v2 live.
          - `expired-latest`: v1 live + v2 expired (backdating v2 `expires_at` via SQLite as in `test_list_omits_expired_secret_metadata`), plus a `"t2"` row on `"prod/key"` to guard tenant isolation; `rotate("prod/key", "new", tenant_id="t1", invalidate_previous=True)` returns `(0, 3)`, latest is `"new"` (v3), `get(version=1)` is `None`, `get(version=2)` is `None`, raw DB `SELECT version, deleted_at IS NOT NULL FROM secrets WHERE path = 'prod/key' AND tenant_id = 't1' ORDER BY version` == `[(1, 1), (2, 1), (3, 0)]`, and `tenant_id="t2"` remains readable.
        * Keep all existing rotation, rollback, concurrency, lock-offload, and reset_hmac tests intact without weakening assertions.

      4. Rejected alternatives:
      - Falling back `old_version` past expired v2 to live v1: steelman — preserves the `old_version > 0` check for live v1; killer evidence — breaks the contracted `get(version=0)` / `list()` / `rotate()` semantics where an expired latest version means no live current version (`old_version == 0`, tested in `test_list_omits_expired_secret_metadata`) and still leaves expired v2 un-invalidated when v1 is absent/expired; revisit_when — global expiry semantics change so latest reads fall back to older versions.
      - Pre-checking `EXISTS` before `UPDATE`: steelman — skips `UPDATE` on brand-new paths; killer evidence — adds an extra query and branch inside the write lock when the indexed `UPDATE ... version < ? AND deleted_at IS NULL` is already a zero-row no-op; revisit_when — profiling shows measurable zero-row update contention.

      5. Required builder self-mutations before submit (copy-aside + sha256sum restore):
      - (a) Reinstate `if invalidate_previous and old_version > 0:` at `sqlite_store.py:281` -> KILLED by `test_rotate_invalidate_previous[expired-latest]`.
      - (b) Add `conn.commit()` immediately before `if invalidate_previous:` -> KILLED by `test_rotate_rolls_back_new_version_when_invalidation_fails`.
      - (c) Drop `AND tenant_id = ?` or change `version < ?` to `version = ?` in the invalidation `UPDATE` -> KILLED by `test_rotate_invalidate_previous[expired-latest]`.
      - Verify ruff, basedpyright --warnings, focused unit/inproc Shield tests, `acdd delta`, `acdd lint`, duplicates/dead_tails, and claim-bound `acdd verify` pass cleanly.
    - |-
      @coordinator Rearchitect round-2 seam correction for `pki-bootstrap-and-policy-sync-hardening` (closing both #441 findings in one unified mechanism; zero new scope paths, zero new modules/subsystems, zero caller signature churn, estimated total net prod LOC ~+160/320 — no budget override needed):

      1. Diagnosis (#441, S6 + `INV-SHIELD-PKI-SAFE-ROUTING`):
         - Finding 1 (High, `services/shield/src/contextunity/shield/db/sqlite_access.py:135`, `non_atomic_mutation` / incomplete remediation of #371 F1c): `run_exclusive` holds `asyncio.Lock` only across the awaiting coroutine frame (`async with lock: return await asyncio.to_thread(...)`). When the awaiting RPC task is cancelled while its worker callable is running, `__aexit__` releases the lock immediately even though the OS worker thread continues running until the callable returns; a queued second write then enters the executor concurrently, consuming both workers in a 2-worker pool and starving unrelated read RPCs.
         - Finding 2 (Medium, `services/shield/src/contextunity/shield/db/sqlite_access.py:16`, `lossy_state_model` / writer lifecycle): `_write_locks` is a module-global `WeakKeyDictionary[AbstractEventLoop, asyncio.Lock]`. On first contention, `asyncio.Lock` (`_LoopBoundMixin`) caches a strong `self._loop` reference inside the dictionary value, creating a module-global -> value -> key strong reference chain that prevents retired/closed event loops from ever being garbage-collected.
         - Sibling/caller sweep (verified via ACDD graph/search): `sqlite_access.py` is the sole user of `WeakKeyDictionary` and `asyncio.Lock` in `services/shield/src/`; `run_exclusive` has exactly 3 production callers, all in `pki_policy.py` (`_set_ceiling`, `sync_project_policy` `reset_hmac`, `rotate_project_key`); `ShieldService`/`PKIHandler` have no close/shutdown hook, and the contested resource being protected from worker starvation is the event loop's default executor.

      2. Scope & Boundary Plan (strictly within existing admitted scope):
         - Production file to edit: `services/shield/src/contextunity/shield/db/sqlite_access.py` ONLY (zero changes to `pki.py`, `pki_policy.py`, `pki_bootstrap.py`, `pki_session.py`, `db/pki.py`, `db/policy.py`, `db/core.py`, or public `sqlite_access.__all__` exports; `get_private_key` and `verify_admin_token` stay untouched per #380/#441).
         - Test file to edit: `services/shield/tests/test_pki.py` ONLY.

      3. Unified Seam Correction in `services/shield/src/contextunity/shield/db/sqlite_access.py`:
         - Replace `_write_locks` (`asyncio.Lock`) with a single private event-loop-scoped FIFO write queue (`_LoopWriteQueue`) owned by `sqlite_access.py` behind the existing `run_exclusive` facade, resolving both findings together (no second queue, no `_LoopBoundMixin` primitives):
           * **Zero-loop-retention registry**: Store `_LoopWriteQueue` in `WeakKeyDictionary[asyncio.AbstractEventLoop, _LoopWriteQueue]` guarded by a short-held `threading.Lock` (held only for dict lookup/insert/evict, never across `await` or I/O, keeping concurrent loops on separate threads safe). `_LoopWriteQueue` holds ONLY `busy: bool`, a monotonic waiter token counter, and an ordered waiter mapping `dict[int, weakref.ref[asyncio.Future[None]]]` — zero strong references to `AbstractEventLoop`, `asyncio.Lock`, or `Future` (each suspended waiter coroutine/task frame owns the strong reference to its waiter `Future`). When a queue transitions back to idle (`not busy` and no remaining waiters), immediately evict its entry from the registry (verifying identity).
           * **FIFO waiting & baton-pass cancellation safety**: When the queue is busy, a caller registers a weakref to its per-call waiter `Future[None]` and awaits it on the event loop (0 worker threads). On `BaseException`/cancellation: remove its waiter token in O(1); if the turn was already handed off on the same tick (`waiter.done() and not waiter.cancelled()`), immediately advance/release the slot so queued writers behind it never deadlock, then re-raise.
           * **Worker-lifetime slot ownership across cancellation**: Once the caller owns the slot, copy `contextvars.copy_context()` (matching `asyncio.to_thread` semantics) and submit the callable directly to the running loop's default executor (`loop.run_in_executor(None, ...)`), releasing the slot immediately if submission raises synchronously. Never expose or cancel the submitted `work` future directly on caller cancellation; instead await a separate per-call `caller_result` future whose resolution is driven exclusively by a done-callback attached to `work` (capturing only `weakref.ref(loop)`, not a strong loop reference).
           * **Completion & cleanup invariants inside `work`'s done-callback**:
             1. Observe `work.exception()` when not cancelled so an exception raised after caller cancellation is never logged as `"Future exception was never retrieved"`.
             2. Propagate the return value or exact exception to `caller_result` if `not caller_result.done()` (leaving cancelled callers unaffected).
             3. In `finally:`, release the slot (handing off to the next live uncompleted waiter in FIFO order, or marking idle and evicting from the registry). Because `caller_result` is resolved inside the same callback, both normal returns/exceptions and cancellations observe strict worker-lifetime serialization with zero fast-path race.
           * **Lint & typing compliance**: Keep PEP 695 `[**P, T]` generic typing on `run_exclusive`, zero `Any`/`cast()`, zero `create_task`/`ensure_future` (`ARCH-ASYNC-NO-DISCARDED-TASK`), zero `suppress(CancelledError)` (`AUDIT-CONC-NO-SUPPRESS-CANCELLED-ERROR`), and cognitive complexity well under 20 (private helpers deepen `sqlite_access.py` without adding exports).

      4. Rejected Alternatives:
         - Dedicated `ThreadPoolExecutor(max_workers=1)` for SQLite writes: steelman — inherently serializes writes across cancellation using a separate thread without custom waiter code; killer_evidence — spawns an unmanaged OS thread with no shutdown lifecycle hook on `ShieldService`/`PKIHandler`/`ShieldDB` (leaking threads per instance or creating an immortal global thread), bypasses `loop.set_default_executor(...)` (breaking the 2-worker executor seam contract), and introduces a second thread pool/queue forbidden by #441; revisit_when — Shield adopts an explicit async service/DB resource manager with owned executor shutdown.
         - Moving queue ownership to a `PKIHandler` instance attribute (`self._write_queue`): steelman — removes the module-global registry and ties state to the handler instance; killer_evidence — the contested resource is the event loop's default executor rather than a single handler (two handlers on one loop would not serialize against each other, while one handler reused across sequential/concurrent loops still requires loop-free or per-loop state), requires churning `pki.py` and `pki_policy.py` signatures and exporting a new queue type from `sqlite_access.py` (worsening `shallow_module`); revisit_when — `ShieldDB` owns explicit async connection pools with async teardown.
         - Keeping `asyncio.Lock` with `asyncio.shield(asyncio.to_thread(...))`: steelman — minimal textual edit; killer_evidence — `async with lock:` still exits and releases the lock on caller cancellation while the shielded worker keeps running (fails Finding 1), `asyncio.Lock` still binds strongly to its loop on contention (fails Finding 2), and `asyncio.shield` returns an already-done inner future directly on fast completions, allowing callers to resume before a done-callback releases the slot; revisit_when — never for `_LoopBoundMixin` values inside `WeakKeyDictionary`.

      5. Required Verification & Mutation Proofs in `services/shield/tests/test_pki.py` (zero wall-clock upper bounds):
         - **Cancellation in-flight two-worker proof** (extending `test_queued_writes_leave_a_worker_for_reads` or sibling matrix through the PKI RPC seam): on `ThreadPoolExecutor(max_workers=2)`, gate write 1 after worker execution starts, queue write 2, cancel task 1 (assert `CancelledError`), verify write 2 does NOT start while write 1 remains gated, verify an unrelated read RPC (`GetProjectPublicKey` / `view_policy` / `IssueSessionToken`) completes on the second worker while write 1 remains gated, then release write 1 and verify write 2 finishes cleanly (plus verify no overlap when write 2 arrives after task 1 is already cancelled).
         - **Cancelled-writer exception & baton-handoff cancellation proofs**: verify a cancelled in-flight writer that raises an exception still wakes the next queued writer with zero unhandled event-loop exceptions (`loop.set_exception_handler`), and verify cancelling a queued waiter right as its turn is granted passes the baton to a third queued writer without deadlocking.
         - **Event-loop GC lifecycle proof (Finding 2)**: run contending PKI writes (and a cancelled in-flight write) inside a fresh `asyncio.run(...)` returning only `weakref.ref(loop)`, drop caller strong references, force `gc.collect()`, and assert `loop_ref() is None` (kills any regression retaining a strong loop or `_LoopBoundMixin` reference).
         - **Builder self-mutation proofs** (copy-aside + `sha256sum`, never `git checkout`/`restore`): prove the new tests fail when (a) cancellation releases the slot before worker exit, (b) a strong loop/`asyncio.Lock` reference is kept in the registry, and (c) the baton-pass release on cancelled-after-wakeup is skipped. Re-run focused `pytest`, `ruff check`, `basedpyright --project pyrightconfig.json --warnings`, and `acdd verify` (0 errors, unchanged clean contours across all 7 files).
    - 'Reply to #457, #460 and #464. (1) Admitted in the spec and synced (eb1e10b1): tests/integration_inproc/test_shield_public_rpc_inproc.py, services/shield/.mise.toml (only the compliance task that imports a deleted module), packages/core/src/contextunity/core/shield_pb2_grpc.py (generated output of compile_protos.sh only). (2) #464: 76 of the 78 verify errors are test functions in the six test files S9 orders deleted. One is a real duplicates.similar error in tests/integration_inproc/shield/test_pki_handler_inproc.py:299 vs :357; fix it. One is not yet identified. The --categories syntax --base run that reported 0 errors evaluated 0 rules and is not evidence; --categories all --base HEAD evaluated 139. (3) No lint waiver is granted: the allow baseline is operator-only, so the coordinator is asking the user. Do not edit .acdd/lint and do not keep or stub tests of deleted modules to satisfy the rule.'
    - 'Operator APPROVED: (1) create the scoped lint allowlist strictly for ONLY those 77 deleted-module test entries ordered by S9, and (2) copy/cherry-pick workflow commit df433767 from main onto run/wave0-s003 (and rebind workflow if required by the upgraded acdd binary, without modifying main branch or running git push). Proceed through verify, review, deliver, reconcile, run_tests, integration_review, and handoff.'
    - |-
      @coordinator Rearchitect seam correction for `rpc-error-status-and-dead-module-removal` (closing both #504 S10 regressions in their canonical owners; zero new scope paths, zero new modules/exports/dependencies, ~+10 net prod LOC keeping task total ~-2,422 vs +350 cap — no budget override needed):

      1. Diagnosis (#504, S10 + `INV-SHIELD-STATUS-CODES` + `INV-SINGLE-OWNER`):
         - Finding 1 (Medium, `services/shield/src/contextunity/shield/service/handlers/pki_session.py:102`, `introduced-regression` / `spec_boundary_mismatch`): `issue_session_token` verifies the bearer at ingress via Core `verify_token_string` (which checks finiteness and `is_expired()` at ingress time `t0`), then yields across async awaits (`require_live_session` on Redis and `run_blocking(_issuance_material, ...)` on SQLite), and only then stamps `now = time.time()` in `_session_claims` and calls `_expiry(requested, now, max_ttl, parent)`. Dropping `or parent_expiry <= now` (present on `HEAD:108`) lets a parent expiring during those awaits clamp the child to `parent_expiry <= now` and return gRPC `OK` with an already-expired child (`exp_unix <= iat`). Sibling sweep (`code_map_explain`): `_expiry` has 1 caller (`_session_claims`); `verify_project_bootstrap_token` has 2 production callers (`issue_session_token` and `rotate_project_key`; rotation does not mint a child lifetime from `parent.exp_unix` and did not re-check expiry on `HEAD`).
         - Finding 2 (Medium, `services/shield/src/contextunity/shield/service/handlers/pki_bootstrap.py:101`, `introduced-regression` / `isolated_bug`): `require_live_session` runs both `is_revoked` and the diagnostic audit-reason read `get_reason` inside `with revocation_state(project_id):`. Once `is_revoked` returns `True`, revocation is confirmed; if only `get_reason` fails, `revocation_state` maps its exception to `ShieldUnavailableError` (`UNAVAILABLE`), regressing `HEAD`'s `rotate_project_key` (which denied immediately) and affecting both `IssueSessionToken` and `RotateProjectKey`. Sibling sweep (`code_map_explain`): `require_live_session` has exactly 2 production callers (`issue_session_token` and `rotate_project_key`), and is the sole production caller of both `RevocationStore.is_revoked` and `RevocationStore.get_reason`. `sync_project_policy`'s `revoke_token`/`revoke_all` writes legitimately remain under `revocation_state` (`UNAVAILABLE` on store failure).
         - Non-goals (settled by #503/#504): Do NOT touch `#502(a)/(b)/(c)` (recorded optional follow-ups), `revocation.py`, `redis_access.py`, `pki_policy.py`, `shield.proto`, `packages/core/**`, or `.acdd/**`.

      2. Scope & Boundary Plan (strictly inside admitted scope):
         - Production files to edit (2 only):
           1. `services/shield/src/contextunity/shield/service/handlers/pki_session.py`
           2. `services/shield/src/contextunity/shield/service/handlers/pki_bootstrap.py`
         - Test files to edit (2 existing seams only):
           1. `tests/integration_inproc/shield/test_session_renewal_security_inproc.py`
           2. `tests/integration_inproc/shield/test_pki_handler_inproc.py`

      3. Minimal Seam Corrections:
         - **`pki_session.py:_expiry` (Finding 1)**:
           * Restore the issuance-time parent lifetime check against `_session_claims`'s `now` before validating `requested.exp_unix`:
             `if parent_expiry is None or parent_expiry <= now: raise ShieldUnauthenticatedError("Parent session token has no valid future expiry")`
           * Matches Core `ContextToken.is_expired(now=now)` (`now >= exp_unix`), covers both the Redis and SQLite await windows, structurally guarantees `child.iat < child.exp_unix <= parent.exp_unix`, and preserves auth-before-validation precedence (`UNAUTHENTICATED` / `SHIELD_UNAUTHENTICATED`).
           * Keep Core `verify_token_string` as the single owner of `exp_unix` finiteness (`INV-SINGLE-OWNER`; do not duplicate `math.isfinite` in Shield).
         - **`pki_bootstrap.py:require_live_session` (Finding 2)**:
           * Keep authoritative state checks (`get_revocation_store()`, `is_revoked(revocation_id)`, and `get_project_epoch(project_id)`) inside `with revocation_state(project_id):` so unknown revocation state still raises `ShieldUnavailableError` (`UNAVAILABLE`):
             ```python
             with revocation_state(project_id):
                 revocations = get_revocation_store()
                 revocation_id = token.revocation_id
                 if not revocation_id or not await revocations.is_revoked(revocation_id):
                     epoch = await revocations.get_project_epoch(project_id)
                     if epoch is not None and (token.iat is None or token.iat < epoch):
                         raise ShieldUnauthenticatedError("Session token predates project epoch")
                     return
             ```
           * Exiting the `with revocation_state` block means revocation is confirmed (`revocation_id` narrowed to `str` by BasedPyright without `assert`/`cast`). Perform best-effort audit-reason enrichment outside `revocation_state`:
             ```python
             try:
                 reason = await revocations.get_reason(revocation_id)
             except Exception:
                 logger.warning(
                     "SECURITY: refused revoked session of project=%s (revocation reason unavailable)",
                     project_id,
                     exc_info=True,
                 )
                 raise ShieldUnauthenticatedError("Session token is revoked") from None
             logger.warning("SECURITY: refused revoked session of project=%s: %s", project_id, reason)
             raise ShieldUnauthenticatedError("Session token is revoked")
             ```
           * Confirmed revocation is unconditionally terminal as `UNAUTHENTICATED` (`SHIELD_UNAUTHENTICATED`) whether `get_reason` returns a string, `None`, or raises; `BaseException`/`CancelledError` is never suppressed (`AUDIT-CONC-NO-SUPPRESS-CANCELLED-ERROR`); the `except Exception:` block explicitly raises (`syntax.swallowed_error` clean); both `RevocationStore.is_revoked` and `RevocationStore.get_reason` keep their live production callers (zero new `dead_tails.phantom_tested`).

      4. Rejected Alternatives:
         - Finding 1 — Re-checking `math.isfinite(parent_expiry)` in Shield `_expiry`: steelman — exact textual match with `HEAD:108`; killer_evidence — Core `verify_token_string` (`token_utils/serialization.py:256`) already owns `is_finite_timestamp(token.exp_unix)` (`INV-SINGLE-OWNER`), and `_expiry` is reachable only after `verify_project_bootstrap_token`, so duplicating it creates an unreachable mutation branch on the public RPC seam; revisit_when — `_expiry` accepts unverified `ContextToken` objects.
         - Finding 1 — Checking parent expiry inside `require_live_session` instead of `_expiry`: steelman — centralizes liveness checks for issuance and rotation; killer_evidence — `issue_session_token` awaits `run_blocking(_issuance_material, ...)` (SQLite) after `require_live_session` and before `_session_claims` reads `now = time.time()`, leaving a race window that can still mint an already-expired child; revisit_when — never for child-expiry clamping.
         - Finding 2 — Single Redis `GET` via `get_reason` only (dropping `is_revoked`): steelman — eliminates the second Redis call on revoked tokens; killer_evidence — `RevocationStore.is_revoked` loses its sole production caller (introducing a new `dead_tails.phantom_tested` warning on public `RevocationStore`, while deleting it breaks public API and hits `syntax.weakened_assertion` on 4 tests in `test_revocation.py`), changes `EXISTS` to `GET` string decoding, and turns a `get_reason` fault into `UNAVAILABLE` instead of testing terminal confirmed denial; revisit_when — `RevocationStore` replaces `is_revoked` with a unified revocation lookup API across public callers.
         - Finding 2 — Dropping `get_reason` audit logging (calling `is_revoked` only): steelman — removes the diagnostic read and `try/except`; killer_evidence — `RevocationStore.get_reason` loses its sole production caller (`dead_tails.phantom_tested`) and removes the operator audit reason asserted by `test_pki_handler_inproc.py:444-445`; revisit_when — security audit logging moves to S-001's audit stream.

      5. Required Verification & Mutation Proofs (zero wall-clock sleeps/upper bounds):
         - Finding 1 (`tests/integration_inproc/shield/test_session_renewal_security_inproc.py`): Using a live parent session (`exp_unix = t0 + 120`) issued over `ShieldTransport` so Core ingress succeeds at `t0`, monkeypatch ONLY `pki_session.time` (`SimpleNamespace(time=lambda: issuance_now)`) in a `@pytest.mark.parametrize` matrix across `issuance_now = parent_exp - 10.0` (renews with `child.iat == issuance_now < child.exp_unix <= parent_exp`), `parent_exp` (exact boundary -> `UNAUTHENTICATED` / `SHIELD_UNAUTHENTICATED`), and `parent_exp + 1.0` (past -> `UNAUTHENTICATED` / `SHIELD_UNAUTHENTICATED`).
         - Finding 2 (`tests/integration_inproc/shield/test_pki_handler_inproc.py::test_revoked_session_cannot_rotate_project_key`): Fold one row (`"token_reason_unavailable"`, `grpc.StatusCode.UNAUTHENTICATED`) into the existing revocation matrix: revoke via real `SyncProjectPolicy(action="revoke_token")`, fault ONLY `fake_redis.get` for `contextunity:revoked:*` keys (leaving `exists` and `contextunity:epoch:*` intact — pure Redis wire boundary, zero internal Shield mocks), assert BOTH `RotateProjectKey` and `IssueSessionToken` (`_renew`) fail with `UNAUTHENTICATED` (and `SHIELD_UNAUTHENTICATED`), `kid` stays unchanged, and the refusal warning is logged without `"admin revoke"`. Keep existing `"token"`, `"epoch"`, `"corrupt_epoch"` rows and `test_rpc_status.py::test_session_bearer_is_refused_while_revocation_state_is_unavailable` (`UNAVAILABLE`) green.
         - Builder self-mutation proofs (copy-aside + `sha256sum`, never `git checkout`/`restore`): kill mutations (M1) remove `or parent_expiry <= now`, (M2) weaken `<=` to `<` on `parent_expiry <= now`, (M3) move `get_reason` back inside `with revocation_state(project_id):` (returns `UNAVAILABLE`), and (M4) widen the `UNAUTHENTICATED` catch to cover `is_revoked` (breaks `UNAVAILABLE` unknown-state test). Run `acdd delta --db ...`, focused `pytest`, `ruff check`, `basedpyright --project pyrightconfig.json --warnings`, `acdd lint --categories all --base HEAD --db ...`, and `acdd verify` before submitting `build`.
    - 'Reply to #539: the four paths are admitted in the S-003 owners and synced. Extend the polish scope and finish. README: only what finding 4 and its sibling check need.'
    deferred_findings:
    - 'Owner: rpc-error-status-and-dead-module-removal. test_pki.py (_AuthContext) and test_cross_tenant_policy.py (_BearerContext) both extend AbortContext with request metadata; move one class to tests/tenant_transport_context.py. This task could not: extend-scope returned TASK_SCOPE_CONFLICT because those files belong to your scope.'
    - '@coordinator owner: S-003 handoff documentation scan. docs/runbooks/shield-policy-sync.md, services/shield/README.md still show --admin-token <value>; replace with --admin-token-file <path>|- (and --hmac-secret-file <path>|-; custom HMAC secrets need >= 32 characters with >= 10 distinct). Both paths are outside S-003 owners, so this task cannot edit them.'
    - 'From master-key-purpose-separation. (1) Owner rpc-error-status-and-dead-module-removal: service/shield_service.py must forward config.key_version(KeyPurpose.SECRET_STORE / SESSION_MATERIAL / TRACE_ARTIFACT) to create_secret_backend(secret_store_key_version=), ShieldDB(key_version=) and TraceArtifactProtector(key_version); service/interceptors.py _get_db should pass the session version too. Until then the service runs every purpose at version 1, so a rotated purpose fails closed in the service. (2) Owner handoff docs: docs/architecture/shield-service.md, docs/environment.md, services/shield/README.md and .env.example need SHIELD_SECRET_STORE_KEY_VERSION, SHIELD_SESSION_MATERIAL_KEY_VERSION, SHIELD_TRACE_ARTIFACT_KEY_VERSION and the commands rotate-purpose-key and migrate-legacy-keys. Upgrade step: stop Shield, run contextshield migrate-legacy-keys once, start Shield; trace artifacts written before the upgrade stay unreadable by contract.'
    - 'Owner rpc-error-status-and-dead-module-removal (services/shield/tests is in its scope): #433 saw one ''database is locked'' failure in a secret-store contention test during a broad run; it passed alone, and the coordinator could not reproduce it in six parallel runs of test_secrets_sqlite.py at load 15. Unproven likely cause: test_concurrent_writers_get_distinct_monotonic_versions queues 24 writers against the 5 s busy timeout, which SQLite does not serve fairly. Keep the BEGIN IMMEDIATE mutation killed while removing the dependence on machine speed; do not raise the production timeout to hide it.'
    - 'Follow-ups outside this task''s scope: (a) services/shield/pyproject.toml still lists opentelemetry-api/sdk, unused after telemetry.py was deleted. (b) Branches that read an in-band ''error'' from Shield are now unreachable against this server: packages/core signing/shield_client.py (SHIELD_DENIED_ERROR), router platform_tools/shield.py, router service/shield_client.py. Callers still fail closed through the RpcError path. (c) Handoff docs: .env.example, README.md, shield.yaml.example, docs/environment.md, docs/architecture/shield-service.md still list SHIELD_ENCRYPTION_BACKEND/KEY, SHIELD_SECRET_ACL_PATH, SHIELD_AUDIT_LOG_PATH and lack SHIELD_SCAN_MAX_CHARS and SHIELD_SCAN_BLOCK_SEVERITY.'
    - 'Optional follow-ups noted during arch_review r2 (#500): (a) omitted tenant_id with multi-tenant token intentionally remains PERMISSION_DENIED per Core resolve_single_tenant_scope. (b) SyncProjectPolicy set_permissions/set_tenants without their list currently narrow the ceiling to empty (fail-closed); consider requiring the field explicitly in a future cleanup. (c) IssueSessionToken ignores non-object requested_token or non-list permissions and falls back to the policy-bounded default grant; consider rejecting malformed types explicitly if callers expect strict validation.'
    - '@coordinator Outside reconcile scope (extend-scope rejects root:reconcile): (1) services/shield/.env.example lists CU_SHIELD_ENABLED, SHIELD_ENCRYPTION_KEY, SHIELD_AUDIT_LOG_PATH, and REVOCATION_KEY_PREFIX, which nothing reads; add the key version and scan variables. (2) services/shield/shield.yaml.example lists audit_log_path, firewall_enabled, revocation_key_prefix, and db_path (field is shield_db_path). (3) infrastructure/.env.services.example lists SHIELD_ENCRYPTION_KEY and REVOCATION_KEY_PREFIX; infrastructure/ansible/inventory/group_vars/all/vars.yml still provisions the shield_encryption_key credential. (4) docker-compose.yml and the Ansible shield.yml.j2 do not pass SHIELD_*_KEY_VERSION or SHIELD_SCAN_*; an operator who rotates a purpose key must add them first (documented). (5) services/shield/pyproject.toml telemetry extra (opentelemetry-api/sdk) is unused; uv.lock changes with it.'
    - 'Handoff follow-ups outside S-003. Deployment owner (P-302): Compose and Ansible pass-through for the three purpose key versions and scan settings, the broken cu_rotate_shield_key task, the unused shield_encryption_key credential. Shield policy owner (S-002): strict shapes for malformed requested_token and omitted policy lists; on renewal the fallback copies the parent grants and does not re-intersect current policy; RotateProjectKey does not recheck bearer expiry after revocation reads. S-001: wrong-type created_by (U2-024). Unowned cleanup: the OpenTelemetry extra in the Shield pyproject and lockfile, in-band error branches in Core and Router Shield clients, a forbid rule against re-adding the retired modules. U2-001 stays planned: only its Shield half is closed.'
  metrics_summary:
    decisions_count: 14
    deferred_findings_count: 8
    failed_traces: 8
    passed_traces: 68
    schema_version: 1
    task_receipts_count: 5
    tasks_cancelled: 0
    tasks_completed: 5
    tasks_total: 5
    total_claims: 75
    total_review_cycles: 8
    total_traces: 83
---

# Shield Service Hardening

## Outcome and Purpose

Close the non-critical Shield findings from the 2026-12-03 audit (`S1`–`S10`,
`D10`, and the Shield part of `X5`) in `0.6`, before
[S-001](../S-001-shieldvault-pg-auth-parity-and-audit.md) and
[S-002](../S-002-signer-cross-tenant-policy-and-recovery.md) rework secrets, audit,
and policy in `0.7`. `S1` (project isolation) and `S2` (audit on every RPC) are
admitted into S-001, which owns those seams.

The 2026-12-03 hotfixes for audit `C1` (`secrets/env_store.py`,
`service/handlers/secrets.py`) and `C7` (`service/handlers/pki_policy.py`) edit
files this milestone touches. Re-verify them before the first claim; this
milestone does not re-admit those fixes.

Authority: [shield service](../../../architecture/shield-service.md),
[security model](../../../architecture/security-model.md),
[ADR-0017](../../../adr/0017-auth-runtime-postures-and-signed-project-binding.md).

---

## Tasks in this milestone

### task: scan-input-bounds-and-severity-policy

```yaml
task_ref: scan-input-bounds-and-severity-policy
target: Cap scan input size, move regex scanning off the event loop with linear-time patterns, and block by configured severity threshold
scope:
- services/shield/src/contextunity/shield/firewall/
- services/shield/tests/firewall/
- services/shield/src/contextunity/shield/service/shield_service.py
- packages/core/src/contextunity/core/grpc_error_classification.py
- packages/core/tests/test_faults.py
tags:
- default
invariants:
- INV-SHIELD-SCAN-BOUNDED
acceptance_criteria:
- 'S4 (Scan: no input size cap, quadratic regexes on the event loop, any flag even MEDIUM blocks): GIVEN an input over the size cap WHEN scanned THEN it is rejected with INVALID_ARGUMENT; GIVEN an adversarial input for the previous quadratic patterns WHEN scanned THEN scan time stays linear and other requests keep being served; GIVEN a MEDIUM finding under a HIGH threshold WHEN evaluated THEN the request passes with the finding reported.'
- 'AUD-002 U2-101 (firewall/pii.py fail-open and raw yaml.safe_load): GIVEN malformed PII YAML, regex compilation failure, or missing Presidio dependency WHEN PIIValidator loads or scans THEN it fails closed via contextunity.core.parsing.yaml_load with 0 hits on AUDIT-PARSING-YAML-SAFE-LOAD-SINGLE-OWNER.'
contract_revision: 1
status: completed
receipt:
  run_id: S-003-20270101223052-3510329-1
  node_cursor: root:scan-input-bounds-and-severity-policy.deliver
  gate_id: deliver
  worker_id: s003-deliver-scan
  claim_revision: 1
  contract_revision: 1
  candidate_tree: dd32191eb04fe0e0c1022936b00c70c12939c150
  committed_oid: fff3cc1ad2204044befd24491579f752fb23ecc1
  accepted_at: 2027-01-02T00:19:41.399Z
  rollup:
    verified_invariants:
      applicable:
      - INV-SHIELD-SCAN-BOUNDED
      verified: []
```

### task: pki-bootstrap-and-policy-sync-hardening

```yaml
task_ref: pki-bootstrap-and-policy-sync-hardening
target: Route PKI requests by parsed key-id structure, authenticate SyncProjectPolicy before key derivation, move PBKDF2 and SQLite work off the event loop, and unify credential errors
scope:
- services/shield/src/contextunity/shield/service/handlers/pki_bootstrap.py
- services/shield/src/contextunity/shield/service/handlers/pki_policy.py
- services/shield/src/contextunity/shield/service/handlers/pki.py
- services/shield/src/contextunity/shield/db/sqlite_access.py
- services/shield/tests/test_pki.py
- services/shield/src/contextunity/shield/service/handlers/pki_session.py
- services/shield/src/contextunity/shield/db/pki.py
- services/shield/src/contextunity/shield/db/policy.py
tags:
- default
invariants:
- INV-SHIELD-PKI-SAFE-ROUTING
acceptance_criteria:
- 'S5 (pki_bootstrap.py:68 ''"hmac" not in token_kid''): GIVEN a project named hmac-reports WHEN its Ed25519 kid is routed THEN it reaches the Ed25519 path.'
- 'S6 (unauthenticated SyncProjectPolicy, sync PBKDF2 on the loop, distinguishable errors; blocking SQLite in async): GIVEN an unauthenticated SyncProjectPolicy call WHEN received THEN it is rejected before any PBKDF2 work; unknown-project and bad-credential failures return the same status and message; PBKDF2 and SQLite calls do not block concurrent RPCs.'
contract_revision: 1
status: completed
receipt:
  run_id: S-003-20270101223052-3510329-1
  node_cursor: root:pki-bootstrap-and-policy-sync-hardening.deliver
  gate_id: deliver
  worker_id: s003-deliver-pki
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 05213fa276e33062228933ec9d5f361cf493ce48
  committed_oid: 1ac03a8c92ea61407f56b992ababb94c679d9df1
  accepted_at: 2027-01-02T02:46:39.655Z
  rollup:
    verified_invariants:
      applicable:
      - INV-SHIELD-PKI-SAFE-ROUTING
      verified: []
```

### task: secret-store-atomicity-and-admin-input

```yaml
task_ref: secret-store-atomicity-and-admin-input
target: Make SQLite secret put and rotate atomic, offload sync SQLite secret operations off the Shield event loop (AUD-002 U2-040), remove secret value previews from Shield handler logs (Shield side of cross-package U2-001), enforce minimum strength for HMAC resets, and read admin tokens and secrets from files or stdin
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
tags:
- default
invariants:
- INV-SHIELD-STORE-ATOMIC
acceptance_criteria:
- 'S7 + AUD-002 U2-040 (secrets/sqlite_store.py put/rotate not atomic and sync sqlite3 inside async def): GIVEN a failure between the write and version invalidation or a concurrent writer holding SQLite lock WHEN put or rotate runs THEN the store commits atomically on a worker thread with 0 hits on AUDIT-SHIELD-NO-SYNC-SQLITE-IN-ASYNC.'
- 'AUD-002 U2-001 (handlers/secrets.py logs safe_log_value(value)): GIVEN put_secret WHEN invoked THEN only path, tenant, and value length are logged with 0 hits on ARCH-SHIELD-NO-SECRET-VALUE-IN-LOG.'
- 'S8 (reset_hmac accepts a 1-character secret; admin tokens on argv): GIVEN reset_hmac with a secret below the minimum length or entropy WHEN invoked THEN it is rejected; admin commands take tokens and secrets from a file or stdin only.'
contract_revision: 1
status: completed
receipt:
  run_id: S-003-20270101223052-3510329-1
  node_cursor: root:secret-store-atomicity-and-admin-input.deliver
  gate_id: deliver
  worker_id: s003-deliver-secrets
  claim_revision: 1
  contract_revision: 1
  candidate_tree: ef278db3656af364ce5010034b284b603f193d76
  committed_oid: 15fc2a050bcb389f1bbda313a75ba5065d30f313
  accepted_at: 2027-01-02T01:08:38.789Z
  rollup:
    verified_invariants:
      applicable:
      - INV-SHIELD-STORE-ATOMIC
      verified: []
```

### task: master-key-purpose-separation

```yaml
task_ref: master-key-purpose-separation
target: Derive per-purpose keys from SHIELD_MASTER_KEY with HKDF and purpose labels, and keep trace-artifact ciphertext readable across secret-store key rotation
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
depends_on:
- secret-store-atomicity-and-admin-input
tags:
- default
invariants:
- INV-SHIELD-PURPOSE-KEYS
acceptance_criteria:
- 'S3 (single SHIELD_MASTER_KEY for all purposes, no HKDF; trace artifacts cannot survive rotation): GIVEN trace artifacts protected before a secret-store key rotation WHEN read after rotation THEN they decrypt; secret-store and trace-artifact keys differ and are derived with HKDF from the master key with distinct labels.'
- GIVEN existing ciphertext written under the undifferentiated master key WHEN the derived scheme is enabled THEN a one-time re-encryption path migrates it, and reading legacy ciphertext after migration fails closed.
contract_revision: 1
status: completed
receipt:
  run_id: S-003-20270101223052-3510329-1
  node_cursor: root:master-key-purpose-separation.deliver
  gate_id: deliver
  worker_id: s003-deliver-keys
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 472f1515cb4791625e6743d530cf416dd8d14b34
  committed_oid: 246f2d7622f5014a7907c89b827160c1fb80ba57
  accepted_at: 2027-01-02T02:10:19.914Z
  rollup:
    verified_invariants:
      applicable:
      - INV-SHIELD-PURPOSE-KEYS
      verified: []
```

### task: rpc-error-status-and-dead-module-removal

```yaml
task_ref: rpc-error-status-and-dead-module-removal
target: Return gRPC status codes instead of in-band error payloads, delete Shield modules with no request-path caller, remove inert config fields, fix the GetStats version, and correct the stale shield.proto Encrypt/Decrypt comment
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
depends_on:
- scan-input-bounds-and-severity-policy
- pki-bootstrap-and-policy-sync-hardening
- master-key-purpose-separation
tags:
- default
invariants:
- INV-SHIELD-STATUS-CODES
acceptance_criteria:
- 'S10 (in-band {''error'': ...} with OK status for not_found and permission_denied): GIVEN a missing resource or a denied caller WHEN any Shield RPC handles it THEN the client receives NOT_FOUND or PERMISSION_DENIED and no OK response carries an error field.'
- 'S9 (dead modules policy.py, delegation.py, middleware.py, compliance*.py, telemetry.py, tls.py; inert config fields; services/shield/AGENTS.md advertises Policy Engine and Delegation that are not on the request path): GIVEN code_map_impact proving no request-path caller WHEN cleanup runs THEN those modules, their __init__ exports, and their tests are deleted, inert config fields are removed, and services/shield/AGENTS.md lists only live components. audit.py is replaced by S-001 and signing/kms.py is decided by S-002.'
- 'X5 (Shield GetStats reports version ''0.4.0''): GIVEN GetStats WHEN called THEN it reports the installed package version.'
- 'D10 (stale shield.proto comment for Encrypt/Decrypt): GIVEN shield.proto WHEN read THEN the Encrypt/Decrypt comments describe the live behavior.'
contract_revision: 1
status: completed
subtasks:
- subtask_ref: dead-module-and-inert-config-removal
  title: dead-module-and-inert-config-removal
  status: completed
  evidence: 'Deleted policy, delegation, middleware, compliance, compliance_checks, compliance_models, compliance_tls, telemetry, tls with their 6 test files and exports after acdd query impact showed only the package facade, each other and their own tests as importers; removed shield_encryption_backend, shield_encryption_key, shield_secret_acl_path, shield_audit_log_path, EncryptionBackendType and ShieldTLSError; added shield_scan_max_chars and shield_scan_block_severity; rewrote services/shield/AGENTS.md with a live component map. pytest services/shield/tests: 560 passed; ruff clean; basedpyright --project pyrightconfig.json --warnings: 0 errors, 0 warnings.'
- subtask_ref: rpc-status-codes-stats-and-proto
  title: rpc-status-codes-stats-and-proto
  status: completed
  evidence: 'All Shield RPC failures raise typed errors mapped by grpc_error_handler; no context.abort and no in-band error reply in services/shield/src. GetStats reports importlib.metadata version. shield.proto comments match live payloads. services/shield/tests + core test_faults/test_security: 756 passed; tests/integration_inproc/shield, router shield client, auth stage b, trace artifacts: pass; basedpyright 0 errors, ruff clean; mutation sweep of 69 mutations: no survivor after closing gaps, files restored by checksum.'
receipt:
  run_id: S-003-20270101223052-3510329-1
  node_cursor: root:rpc-error-status-and-dead-module-removal.deliver
  gate_id: deliver
  worker_id: s003-deliver-rpc
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 1b2c94d6e5e905b0f960507b0d58446ed4573418
  committed_oid: f1785c9117460065b5195702705202a45467cbfa
  accepted_at: 2027-01-02T07:13:48.579Z
  rollup:
    verified_invariants:
      applicable:
      - INV-SHIELD-STATUS-CODES
      verified: []
```
