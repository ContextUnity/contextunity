---
id: AUD-002
title: "Consolidated Multi-Model Codebase Deep Audit (Fable + Carbon + Astra)"
spec: audits
status: active
audit_date: "2026-12-31"
baseline_ref: "4c779185"
target_release: "0.7"
audit_scope: "full-workspace-deep-audit-consolidated"
---

# AUD-002: Consolidated Multi-Model Codebase Deep Audit

Canonical, deduplicated workspace audit consolidated from three independent deep scans
against baseline `4c779185` (`audit/base-acdd-v095`):

- **Run A (`Fable -> Carbon`)**: 71 verified findings + 13 `ARCH-*` rules (independent review PASS).
- **Run B (`Carbon -> Fable`)**: 50 verified findings + 19 `AUDIT-*` rules (independent review PASS; all 4 non-blocking `#236` notes remediated here).
- **Run C (`Astra`, 3 of 4 lenses; `security_confinement` refused by model safety filter)**: 51 raw / 44 deduplicated findings, 100% live-verified true positives (25 brand-new defects missed by both Fable and Carbon).

All **119 canonical findings** (`U2-001`..`U2-119`) are deduplicated against `AUD-001` (`DEF-006`..`DEF-019`).
Static guard rules live in `.acdd/lint/rules-audit.yaml` (**39** deduplicated zero-FP `warn` ratchet rules, `426/426` `acdd lint eval` pass, `0` workspace errors).
Findings are marked `status: active` with `owner_spec` **only** when that spec's `owners:` globs cover 100% of `affected_paths`; cross-owner findings remain `status: planned` until scheduled into a dedicated remediation spec.

## Security & Confinement Findings

### finding: shield-put-secret-log-leak-and-formatter-redaction-gaps

<!-- provenance: Fable:A2-002 | Carbon:AUD-002-014 -->

```yaml
finding_id: U2-001
category: security
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/shield/src/contextunity/shield/service/handlers/secrets.py
  - services/shield/src/contextunity/shield/service/shield_service.py
  - packages/core/src/contextunity/core/logging.py
locations:
  - services/shield/src/contextunity/shield/service/handlers/secrets.py:179
  - services/shield/src/contextunity/shield/service/handlers/secrets.py:184
  - services/shield/src/contextunity/shield/service/shield_service.py:232
  - services/shield/src/contextunity/shield/service/shield_service.py:234
  - packages/core/src/contextunity/core/logging.py:23
  - packages/core/src/contextunity/core/logging.py:70
  - packages/core/src/contextunity/core/logging.py:147
  - packages/core/src/contextunity/core/logging.py:180
summary: "SecretsHandler.put_secret logs value=%s via safe_log_value(value) at INFO (exposing up to 240 chars of plaintext secret values unmatched by SECRET_PATTERNS), ContextUnitFormatter leaves log_data['exception'] tracebacks unredacted, and SECRET_PATTERNS misses URI userinfo passwords, hyphenated sk-proj-*/sk-ant-* keys, and 3-part ContextToken/JWT bearers. Additional detail (A2-002): Latent leak, not live today. SecretsHandler.put_secret (handlers/secrets.py:161) logs safe_log_value(value) at INFO (lines 179-184), and the method has no production caller: the live ShieldService.PutSecret RPC logs path, tenant and created_by only (shield_service.py:232) and calls self.secrets.backend.put directly (line 234). S-001 task live-secret-auth-parity (subtask wire-secrets-handler-in-service) delegates the secret RPCs to SecretsHandler, and that wiring makes the log line run on every PutSecret. safe_log_value is a 240-character preview plus pattern redaction; SECRET_PATTERNS (logging.py:23-30) match only a keyword prefix followed by ':' or '=', bearer/basic, (sk-|pk-) followed by 32 or more alphanumerics, 32 or more hex characters, or a PEM block. A bare password, prompt text, base64 or Fernet key, or a hyphenated API key matches none of them and would be written verbatim to the Shield service log."
remediation: "Remove value=%s from SecretsHandler.put_secret logging entirely, pass formatted exception tracebacks through redact_secrets in ContextUnitFormatter, and extend SECRET_PATTERNS to redact URI userinfo credentials, segmented API keys, and dotted/colon-delimited Bearer tokens. In handlers/secrets.py, log path, tenant and value length only and never pass the secret value to a logger. Land this in S-001 live-secret-auth-parity before or with the subtask that routes ShieldService.PutSecret through SecretsHandler.put_secret. core/logging.py is cited as evidence of the pattern limits and needs no change."
lint_guard:
  kind: rule
  rules:
    - ARCH-SHIELD-NO-SECRET-VALUE-IN-LOG
  detail: "Warn ratchet on safe_log_value(...) under services/shield/.../service/handlers/; 1 live hit (secrets.py:184), inside S-001 owners."
```

### finding: shield-forge-world-readable-sqlite-and-cwd-dotenv-load

<!-- provenance: Fable:A2-019 | Carbon:AUD-002-016 -->

```yaml
finding_id: U2-002
category: security
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/shield/src/contextunity/shield/db/core.py
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py
  - services/shield/src/contextunity/shield/config.py
  - services/shield/src/contextunity/shield/service/interceptors.py
  - services/shield/src/contextunity/shield/service/shield_service.py
  - services/shield/src/contextunity/shield/cli.py
  - services/forge/src/contextunity/forge/dashboard/host.py
locations:
  - services/shield/src/contextunity/shield/db/core.py:57
  - services/shield/src/contextunity/shield/db/core.py:102
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:99
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:108
  - services/shield/src/contextunity/shield/config.py:71
  - services/shield/src/contextunity/shield/service/interceptors.py:106
  - services/shield/src/contextunity/shield/service/shield_service.py:106
  - services/shield/src/contextunity/shield/cli.py:45
  - services/shield/src/contextunity/shield/cli.py:59
  - services/forge/src/contextunity/forge/dashboard/host.py:47
summary: "ShieldDBCore, SqliteSecretStore, and Forge SqlitePrefs create SQLite DB/WAL/SHM files under ambient umask (0o644 world-readable instead of 0o700/0o600), and contextshield CLI auto-injects untrusted Path.cwd() / '.env' variables directly into os.environ. Additional detail (A2-019): ShieldDB and SqliteSecretStore create the parent directory and the SQLite file with the process umask; no chmod or mode is applied anywhere under services/shield/src, unlike router/cortex/fault_spool_store.py and core/atomic_io.py (0700/0600). The file holds Ed25519 private keys and HMAC secrets (plaintext PEM in dev mode), admin_token_hash and policy columns, so another local account can read key material or overwrite the admin hash. Three different default paths are in use: 'data/shield.db' relative to the working directory (config.py:71, interceptors.py:106) and '/opt/contextunity.shield/data/shield.db' (shield_service.py:106)."
remediation: "Create SQLite parent directories with mode 0o700 and pre-create/chmod DB, WAL, and SHM files to 0o600, and remove implicit Path.cwd() / '.env' os.environ mutation from services/shield/src/contextunity/shield/cli.py. Create the database through one owner that applies 0700 on the directory and 0600 on the file and resolves a single state path (reuse core/config/paths.py)."
lint_guard:
  kind: rule
  rules:
    - AUDIT-SEC-NO-ENVIRON-MUTATION-IN-SERVICES
  detail: "AUDIT-SEC-NO-ENVIRON-MUTATION-IN-SERVICES flags os.environ[...] = ... mutations across service and Django production code."
```

### finding: router-tool-context-user-session-and-redis-memory-bounds

<!-- provenance: Fable:A2-021 | Carbon:AUD-002-021 -->

```yaml
finding_id: U2-003
category: security
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/router/src/contextunity/router/modules/tools/redis_memory.py
  - services/router/src/contextunity/router/modules/tools/__init__.py
  - services/router/src/contextunity/router/modules/tools/secure_context.py
locations:
  - services/router/src/contextunity/router/modules/tools/redis_memory.py:89
  - services/router/src/contextunity/router/modules/tools/redis_memory.py:94
  - services/router/src/contextunity/router/modules/tools/redis_memory.py:98
  - services/router/src/contextunity/router/modules/tools/redis_memory.py:103
  - services/router/src/contextunity/router/modules/tools/__init__.py:313
  - services/router/src/contextunity/router/modules/tools/secure_context.py:108
  - services/router/src/contextunity/router/modules/tools/redis_memory.py:84
  - services/router/src/contextunity/router/modules/tools/redis_memory.py:284
summary: "inject_authoritative_context overwrites user_id only when token.user_id is truthy and never binds session_id, leaving user_id (under userless service session tokens) and session_id agent-controllable in brain_memory_tools and redis_memory, while redis_memory omits project_id from Redis keys and enforces no value-size or TTL ceilings. Additional detail (A2-021): tenant_id comes from the token, but session_id, key, value and ttl_seconds of store_memory, retrieve_memory, get_session_data and clear_memory are model-supplied tool arguments used directly in the keys 'memory:{tenant}:{session}:{key}' and 'session:{tenant}:{session}'. A prompt-injected agent reads, overwrites or clears another user's session memory in the same tenant by naming that session_id. ttl_seconds has no ceiling and value has no size cap."
remediation: "Always overwrite tool user_id from verified execution authority (forcing None or explicit service principal when token.user_id is None), bind session_id to the active run context, namespace redis_memory keys by (tenant_id, project_id), and cap value byte size and ttl_seconds. Derive session and user scope from the verified token or graph run context; clamp ttl and value size."
lint_guard:
  kind: not_lintable
  detail: "Authority binding of tool arguments; guard with a tool-level isolation test in services/router/tests/unit/tools asserting a foreign session_id is rejected."
```

### finding: router-register-manifest-bundle-posture-downgrade

<!-- provenance: Carbon:AUD-002-001 -->

```yaml
finding_id: U2-004
category: security
severity: high
status: active
discovered_at: "2026-12-31"
owner_spec: R-104
owner_task: registration-lifecycle-integrity
affected_paths:
  - services/router/src/contextunity/router/service/mixins/registration.py
  - services/router/src/contextunity/router/service/registration_auth.py
locations:
  - services/router/src/contextunity/router/service/mixins/registration.py:205
  - services/router/src/contextunity/router/service/registration_auth.py:50
  - services/router/src/contextunity/router/service/registration_auth.py:87
summary: "RegisterManifest reads services.shield.enabled from the unverified request bundle before signature verification, allowing the unverified bundle to select shared-secret HMAC verification (registration_auth.py:92-105) instead of Shield Ed25519 session verification before bundle authenticity is established."
remediation: "Resolve registration auth posture strictly from Router deployment C0 configuration rather than unverified request bundle fields, and reject bundles whose declared posture disagrees with deployment authority."
lint_guard:
  kind: not_lintable
  detail: "Deployment-config vs request-payload auth posture resolution is guarded by services/router/tests/unit/test_registration_integrity.py."
```

### finding: ed25519-unsigned-kid-cache-bypass-and-authority-confusion

<!-- provenance: Carbon:AUD-002-009 -->

```yaml
finding_id: U2-005
category: security
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/ed25519.py
  - services/shield/src/contextunity/shield/service/handlers/pki_session.py
  - services/shield/src/contextunity/shield/service/interceptors.py
  - packages/core/src/contextunity/core/security/backend_resolver.py
  - packages/core/src/contextunity/core/security/interceptors.py
locations:
  - packages/core/src/contextunity/core/ed25519.py:166
  - packages/core/src/contextunity/core/ed25519.py:179
  - services/shield/src/contextunity/shield/service/handlers/pki_session.py:231
  - services/shield/src/contextunity/shield/service/interceptors.py:130
  - services/shield/src/contextunity/shield/service/interceptors.py:138
  - packages/core/src/contextunity/core/security/backend_resolver.py:291
  - packages/core/src/contextunity/core/security/backend_resolver.py:340
summary: "While unknown-(project_id, kid) negative-cache throttling is owned by P-003 (AC K8), registered projects still leave outer kid excluded from the Ed25519 signing domain (signing only payload_b64), _bootstrap_ed25519_from_shield accepts tokens when Shield's returned_kid != requested kid instead of rejecting mismatched key IDs, and ShieldPermissionInterceptor discards key_version and stored kid so outer kid tampering misclassifies VerifierAuthority."
remediation: "Bind kid into the Ed25519 signing input (f'{kid}.{payload_b64}'), reject tokens in _bootstrap_ed25519_from_shield whenever Shield's returned_kid != requested kid (composing with P-003 K8 negative caching), and enforce exact stored kid equality in ShieldPermissionInterceptor._build_verifier_backend."
lint_guard:
  kind: not_lintable
  detail: "Cryptographic signing domain coverage and verifier returned_kid equality are verified by token tamper unit tests in packages/core/tests/ and services/shield/tests/."
```

### finding: django-mcp-cookie-auth-missing-csrf-origin-host-guards

<!-- provenance: Carbon:AUD-002-010 -->

```yaml
finding_id: U2-006
category: security
severity: high
status: completed
discovered_at: "2026-12-31"
verified_in: "P-310 (django-mcp-auth-and-jsonrpc-hardening and integration polish): check_mcp_post guards every HTTP and ASGI POST (Host, Origin, Content-Type, credentials, Django CSRF for sessions) before dispatch, verified by test_post_guard_matrix."
owner_spec: P-310
owner_task: django-mcp-auth-and-jsonrpc-hardening
affected_paths:
  - packages/django/src/contextunity/django/tools/mcp_server.py
  - packages/django/src/contextunity/django/tools/auth.py
locations:
  - packages/django/src/contextunity/django/tools/mcp_server.py:329
  - packages/django/src/contextunity/django/tools/mcp_server.py:370
  - packages/django/src/contextunity/django/tools/auth.py:80
summary: "McpJsonRpcServer authorizes POST <mount_path> via ambient browser Django sessionid cookies without checking CSRF tokens, Origin/Sec-Fetch-Site headers, Host headers (DNS rebinding), or Content-Type: application/json, allowing cross-site text/plain POSTs to invoke privileged federated tools."
remediation: "Require Content-Type: application/json and Host allowlist validation on all MCP HTTP/ASGI POST requests, and enforce Origin/Sec-Fetch-Site plus Django CSRF verification whenever cookie-based session auth is used instead of an Authorization header."
lint_guard:
  kind: not_lintable
  detail: "HTTP/ASGI CSRF, Origin, Host, and Content-Type protocol guards are verified by unit tests in packages/django/tests/test_mcp_security_and_contracts.py."
```

### finding: django-mcp-raw-project-secret-bearer-and-non-loopback-no-auth

<!-- provenance: Carbon:AUD-002-011 -->

```yaml
finding_id: U2-007
category: security
severity: high
status: completed
discovered_at: "2026-12-31"
verified_in: "P-310 (django-mcp-auth-and-jsonrpc-hardening): the MCP bearer is the dedicated CU_DJANGO_MCP_BEARER, CU_PROJECT_SECRET is never read, and no-auth is loopback-only at bind and request level; AUDIT-SEC-NO-RAW-PROJECT-SECRET-ENV has 0 hits."
owner_spec: P-310
owner_task: django-mcp-auth-and-jsonrpc-hardening
affected_paths:
  - packages/django/src/contextunity/django/tools/auth.py
  - packages/django/src/contextunity/django/management/commands/cu_tools.py
  - packages/django/src/contextunity/django/tools/mcp_server.py
locations:
  - packages/django/src/contextunity/django/tools/auth.py:49
  - packages/django/src/contextunity/django/tools/auth.py:54
  - packages/django/src/contextunity/django/management/commands/cu_tools.py:68
  - packages/django/src/contextunity/django/management/commands/cu_tools.py:159
summary: "django/tools/auth.py uses raw CU_PROJECT_SECRET bootstrap material as a static HTTP Authorization bearer (violating ADR-0017), and cu_tools mcp --no-auth permits binding an unauthenticated tool-execution HTTP server on non-loopback interfaces (0.0.0.0)."
remediation: "Verify scoped ContextToken bearers (or a dedicated CU_DJANGO_MCP_BEARER distinct from CU_PROJECT_SECRET) and fail closed when --no-auth is combined with a non-loopback bind host."
lint_guard:
  kind: rule
  rules:
    - AUDIT-SEC-NO-RAW-PROJECT-SECRET-ENV
  detail: "AUDIT-SEC-NO-RAW-PROJECT-SECRET-ENV flags direct get_env('CU_PROJECT_SECRET') reads outside Core config and signing modules."
```

### finding: forge-http-auth-revocation-and-bearer-substitution

<!-- provenance: Carbon:AUD-002-012 -->

```yaml
finding_id: U2-008
category: security
severity: high
status: completed
discovered_at: "2026-12-31"
verified_in: "F-003 (c7af8a2d): one async verifier covers headers, login and browser sessions with revocation, project binding and exact-token binding, verified by test_forge_auth_hardening.py (0 hits on AUDIT-SEC-FORGE-AUTH-SINGLE-VERIFIER)."
owner_spec: F-003
owner_task: forge-http-auth-revocation-and-sri
affected_paths:
  - services/forge/src/contextunity/forge/auth/middleware.py
  - services/forge/src/contextunity/forge/auth/operator_bearer.py
  - services/forge/src/contextunity/forge/auth/login.py
locations:
  - services/forge/src/contextunity/forge/auth/middleware.py:36
  - services/forge/src/contextunity/forge/auth/middleware.py:104
  - services/forge/src/contextunity/forge/auth/middleware.py:147
  - services/forge/src/contextunity/forge/auth/operator_bearer.py:27
  - services/forge/src/contextunity/forge/auth/operator_bearer.py:56
  - services/forge/src/contextunity/forge/auth/operator_bearer.py:66
  - services/forge/src/contextunity/forge/auth/login.py:66
  - services/forge/src/contextunity/forge/auth/login.py:95
summary: "Forge HTTP auth middleware and login call sync extract_and_verify_token_from_http_request without awaiting is_token_revoked, store an empty bearer on X-Context-Token requests so resolve_operator_bearer_string silently substitutes CU_FORGE_BOOTSTRAP_BEARER, fall back to _verify_cli_local_hmac_bearer without project-binding validation, and leave _WRITE_PATHS empty."
remediation: "Consolidate Forge HTTP/session token verification into one async verifier that awaits is_token_revoked, enforces resolve_verified_project_binding, captures the exact matched token from Authorization or X-Context-Token without falling back to CU_FORGE_BOOTSTRAP_BEARER on user requests, and populates _WRITE_PATHS for mutating routes."
lint_guard:
  kind: rule
  rules:
    - AUDIT-SEC-FORGE-AUTH-SINGLE-VERIFIER
  detail: "AUDIT-SEC-FORGE-AUTH-SINGLE-VERIFIER flags direct calls to sync extract_and_verify_token_from_http_request and verify_token_string inside services/forge."
```

### finding: operator-url-userinfo-spoof-and-ipv6-loopback-misparse

<!-- provenance: Carbon:AUD-002-015 -->

```yaml
finding_id: U2-009
category: security
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/operator_credentials.py
  - packages/cli/src/contextunity/cli/operator_policy.py
locations:
  - packages/core/src/contextunity/core/operator_credentials.py:89
  - packages/core/src/contextunity/core/operator_credentials.py:93
  - packages/cli/src/contextunity/cli/operator_policy.py:77
summary: "brain_url_is_local parses host via normalized.split(':', 1)[0], misclassifying http://127.0.0.1:80@attacker.example:50050 as local loopback while rejecting valid IPv6 [::1]:50051, and validate_profile_for_use records no Router audience URL, permitting local CU_PLATFORM_SECRET bearer exfiltration to remote hosts."
remediation: "Parse authority with urllib.parse.urlsplit (rejecting any URL containing userinfo username/password and supporting bracketed IPv6 hostname), and bind remote credential profiles to explicit per-service target audiences."
lint_guard:
  kind: not_lintable
  detail: "URL userinfo rejection, IPv6 loopback parsing, and credential destination binding are guarded by packages/core/tests/ and packages/cli/tests/."
```

### finding: router-fault-spool-cross-tenant-scoped-admin-access

<!-- provenance: Carbon:AUD-002-017 -->

```yaml
finding_id: U2-010
category: security
severity: high
status: active
discovered_at: "2026-12-31"
owner_spec: R-104
owner_task: router-outbound-ssrf-fault-spool-and-async-hardening
affected_paths:
  - services/router/src/contextunity/router/service/interceptors.py
  - services/router/src/contextunity/router/service/mixins/fault_spool.py
locations:
  - services/router/src/contextunity/router/service/interceptors.py:48
  - services/router/src/contextunity/router/service/mixins/fault_spool.py:32
  - services/router/src/contextunity/router/service/mixins/fault_spool.py:70
  - services/router/src/contextunity/router/service/mixins/fault_spool.py:94
  - services/router/src/contextunity/router/service/mixins/fault_spool.py:128
  - services/router/src/contextunity/router/service/mixins/fault_spool.py:152
summary: "FaultSpoolMixin RPCs require only admin:read or admin:write without requiring admin:all or scoping records to token.allowed_tenants, allowing a single-tenant admin token to list, replay, discard, or purge other tenants' queued UDB fault records, and all 5 RPC methods omit @grpc_error_handler."
remediation: "Require Permissions.ADMIN_ALL (PlatformBound) for instance-wide replay/purge/status or filter ListFaultSpoolRecords and authorize DiscardFaultSpoolRecord strictly against token.allowed_tenants, and wrap all 5 RPCs with @grpc_error_handler."
lint_guard:
  kind: not_lintable
  detail: "Tenant-scoped vs platform-wide FaultSpool RPC authorization is verified by multi-tenant RPC authorization tests in services/router/tests/."
```

### finding: brain-admin-get-cells-leaks-private-user-cell-previews

<!-- provenance: Carbon:AUD-002-018 -->

```yaml
finding_id: U2-011
category: security
severity: high
status: active
discovered_at: "2026-12-31"
owner_spec: B-002
owner_task: brain-analytics-privacy-pool-and-pagination-parity
affected_paths:
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py
  - services/brain/src/contextunity/brain/storage/sqlite/admin_memory_ops.py
  - services/brain/src/contextunity/brain/service/handlers/admin.py
locations:
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:289
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:311
  - services/brain/src/contextunity/brain/storage/sqlite/admin_memory_ops.py:17
  - services/brain/src/contextunity/brain/service/handlers/admin.py:251
summary: "AdminGetCells queries PostgreSQL over admin_connection() (app.current_user = '*') and SQLite without filtering visibility IN ('tenant', 'public'), leaking 200-character plaintext content previews of every user's visibility='private' BrainCells to tenant-scoped admin:read callers."
remediation: "Filter AdminGetCells to visibility IN ('tenant', 'public') on both PostgreSQL and SQLite (or restrict private-cell metadata without content previews to explicit user-bound queries)."
lint_guard:
  kind: not_lintable
  detail: "Private-cell visibility confinement on AdminGetCells is verified by PostgreSQL/SQLite storage parity tests in services/brain/tests/."
```

### finding: worker-status-prefix-s3-key-traversal-and-huey-rediss

<!-- provenance: Carbon:AUD-002-020 -->

```yaml
finding_id: U2-012
category: security
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/worker/src/contextunity/worker/workflow_rpcs.py
  - services/worker/src/contextunity/worker/service.py
  - services/worker/src/contextunity/worker/trace_artifact_archive.py
  - services/worker/src/contextunity/worker/engines/huey_engine.py
  - packages/core/src/contextunity/core/sdk/execution_trace_artifacts.py
locations:
  - services/worker/src/contextunity/worker/workflow_rpcs.py:135
  - services/worker/src/contextunity/worker/service.py:141
  - services/worker/src/contextunity/worker/trace_artifact_archive.py:38
  - services/worker/src/contextunity/worker/trace_artifact_archive.py:68
  - services/worker/src/contextunity/worker/trace_artifact_archive.py:127
  - services/worker/src/contextunity/worker/trace_artifact_archive.py:164
  - services/worker/src/contextunity/worker/engines/huey_engine.py:38
  - packages/core/src/contextunity/core/sdk/execution_trace_artifacts.py:21
summary: "Worker GetTaskStatus falls back to tenant-wide prefix f'{tenant_id}:' when token.project_binding is None instead of rejecting unbound tokens; _SAFE_ID_PATTERN allows '/' and '..' in tenant_id/project_id joined into S3 archive keys while S3TraceArtifactArchive allocates an unclosed timeout-free boto3 client per RPC and reads unbounded S3 bodies; and get_huey drops rediss:// TLS and ACL username from REDIS_URL."
remediation: "Reuse _workflow_resource_prefix (or reject project_binding is None) in GetTaskStatus, forbid '/' and '..' in _SAFE_ID_PATTERN, cache S3 clients per profile with botocore timeouts and bounded Body.read(max_bytes + 1), and pass ssl/username connection parameters in get_huey for rediss:// URLs."
lint_guard:
  kind: not_lintable
  detail: "Project-binding prefix enforcement, S3 key traversal rejection, bounded S3 reads, and rediss:// Huey URL parsing are guarded by services/worker/tests/ and packages/core/tests/."
```

### finding: router-file-download-dns-rebinding-ssrf

<!-- provenance: Fable:A2-001 -->

```yaml
finding_id: U2-013
category: security
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/ingest.py
  - packages/core/src/contextunity/core/security/utils.py
  - packages/core/src/contextunity/core/security/fetch.py
locations:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/ingest.py:56
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/ingest.py:74
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/ingest.py:80
  - packages/core/src/contextunity/core/security/utils.py:117
  - packages/core/src/contextunity/core/security/fetch.py:99
summary: "router_file_download calls validate_safe_url, which resolves the host, approves the peer address and discards it (utils.py:117-118); _download_http_content then opens http.client.HTTP(S)Connection by hostname, so DNS resolves a second time. A URL from graph state that answers public on the first lookup and loopback, link-local or internal on the second reaches internal endpoints, and the tool's basic-auth header or api_key query parameter is sent to that peer. The pinned-peer owner fetch_safe_url (fetch.py:94-99) is not used here."
remediation: "Route the download through contextunity.core.security.fetch.fetch_safe_url (pinned peer, no redirects, byte cap) and delete the http.client path."
lint_guard:
  kind: rule
  rules:
    - ARCH-NET-NO-RAW-HTTP-CONNECTION
  detail: "Warn ratchet on http.client.HTTP(S)Connection(...) in production zones; 2 live hits, both in ingest.py (lines 74 and 80)."
```

### finding: forge-admin-dashboard-third-party-cdn-scripts-without-sri

<!-- provenance: Fable:A2-055 | Carbon:AUD-002-013 -->

```yaml
finding_id: U2-014
category: security
severity: medium
status: completed
discovered_at: "2026-12-31"
verified_in: "F-003 (c7af8a2d, 99234d61): every external script tag carries a catalog sha384 digest and pin_script_integrity clears unpinned loader URLs from grid-view-config, verified by the HTML-parser census in test_forge_auth_hardening.py."
owner_spec: F-003
owner_task: forge-http-auth-revocation-and-sri
affected_paths:
  - services/forge/src/contextunity/forge/dashboard/templates/base.html
  - services/forge/src/contextunity/forge/dashboard/templates/dashboard/grid_templates/agent_hierarchy_body.html
  - services/forge/src/contextunity/forge/auth/web_security.py
  - services/forge/src/contextunity/forge/dashboard/render.py
locations:
  - services/forge/src/contextunity/forge/dashboard/templates/base.html:17
  - services/forge/src/contextunity/forge/dashboard/templates/dashboard/grid_templates/agent_hierarchy_body.html:36
  - services/forge/src/contextunity/forge/auth/web_security.py:26
  - services/forge/src/contextunity/forge/dashboard/render.py:21
  - services/forge/src/contextunity/forge/auth/web_security.py:28
summary: "Forge admin:all dashboard templates and render host load htmx.org@1.9.10 from unpkg.com and echarts@5.4.3 from cdn.jsdelivr.net without Subresource Integrity hashes while whitelisting both CDNs in script-src CSP."
remediation: "Vendor htmx.min.js and echarts.min.js under services/forge static assets (matching cu-theme) and restrict CSP script-src to 'self', or pin exact sha384 integrity attributes."
lint_guard:
  kind: not_lintable
  detail: "HTML attribute presence in Jinja templates is outside the Python rule set; guard with a template test in services/forge/tests asserting every external script tag carries integrity."
```

### finding: brain-cell-payload-bounds-and-sqlite-json-path-injection

<!-- provenance: Fable:A2-057 | Carbon:AUD-002-019 -->

```yaml
finding_id: U2-015
category: security
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/src/contextunity/brain/payloads/knowledge.py
  - services/brain/src/contextunity/brain/payloads/synapses.py
  - services/brain/src/contextunity/brain/payloads/conversation_history.py
  - services/brain/src/contextunity/brain/payloads/admin.py
  - services/brain/src/contextunity/brain/storage/sqlite/cells.py
locations:
  - services/brain/src/contextunity/brain/payloads/knowledge.py:20
  - services/brain/src/contextunity/brain/payloads/knowledge.py:21
  - services/brain/src/contextunity/brain/payloads/synapses.py:155
  - services/brain/src/contextunity/brain/payloads/conversation_history.py:30
  - services/brain/src/contextunity/brain/payloads/admin.py:33
  - services/brain/src/contextunity/brain/payloads/admin.py:64
  - services/brain/src/contextunity/brain/payloads/admin.py:115
  - services/brain/src/contextunity/brain/payloads/knowledge.py:13
  - services/brain/src/contextunity/brain/payloads/knowledge.py:33
  - services/brain/src/contextunity/brain/storage/sqlite/cells.py:193
summary: "UpsertCellPayload and QueryCellsPayload enforce no max_length or metadata key-count bounds below the 50 MiB gRPC frame cap, and SQLite query_cells interpolates unescaped metadata_filter keys via f'$.\"{key}\"' into json_extract. Additional detail (A2-057): UpsertCell content and metadata, and synapse and conversation metadata, are bounded only by the 50 MiB transport limit. The admin payloads bound limit (1..1000) and three id fields (max_length 256) but put no bound on hours or agent_id and no upper bound on offset; hours reaches SQL as make_interval(hours => ...), so hours=0 or a negative value passes validation and yields an empty result that is indistinguishable from 'no traces'. B-002 B8 owns blackboard payload bounds only."
remediation: "Enforce explicit max_length and metadata entry bounds on UpsertCellPayload and QueryCellsPayload, and validate/escape SQLite metadata_filter keys against a strict identifier grammar (or compare parsed JSON dicts safely) matching PostgreSQL @> containment. Add max_length or byte caps and ge/le bounds in the payload models."
lint_guard:
  kind: not_lintable
  detail: "Field-level bounds; guard with a payload validation table test in services/brain/tests/test_payload_contracts.py."
```

### finding: grpc-servers-lack-concurrency-cap-and-pre-auth-bounds

<!-- provenance: Fable:A2-016 -->

```yaml
finding_id: U2-016
category: security
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/src/contextunity/brain/service/composition.py
  - services/router/src/contextunity/router/service/server.py
  - services/worker/src/contextunity/worker/server.py
  - services/shield/src/contextunity/shield/service/server.py
  - services/router/src/contextunity/router/service/interceptors.py
  - services/router/src/contextunity/router/service/mixins/registration.py
locations:
  - services/brain/src/contextunity/brain/service/composition.py:83
  - services/brain/src/contextunity/brain/service/composition.py:88
  - services/router/src/contextunity/router/service/server.py:146
  - services/router/src/contextunity/router/service/server.py:151
  - services/worker/src/contextunity/worker/server.py:53
  - services/shield/src/contextunity/shield/service/server.py:32
  - services/router/src/contextunity/router/service/interceptors.py:94
  - services/router/src/contextunity/router/service/mixins/registration.py:167
  - services/router/src/contextunity/router/service/mixins/registration.py:205
summary: "No gRPC server sets maximum_concurrent_rpcs (0 matches in services and packages). Brain and Router raise grpc.max_receive_message_length to 50 MiB; the permission interceptor runs after gRPC has received and deserialized the unary request, so an unauthenticated peer makes them buffer up to 50 MiB per call with unbounded parallelism (Worker and Shield keep the 4 MiB default). Router RegisterManifest bypasses the interceptor, canonicalizes and hashes the whole bundle (registration.py:167) and only then verifies the token (registration.py:205). P-005 limits verified tokens only and lists network-level limits as a non-goal."
remediation: "Set maximum_concurrent_rpcs, lower the default receive limit with per-RPC opt-in, and verify the registration token before hashing the bundle."
lint_guard:
  kind: planned_rule
  detail: "Expressible as grpc.aio.server($$$) without the maximum_concurrent_rpcs keyword; 11 live call sites include local-mode servers and interceptor self-check helpers, so the production-composition zone needs calibration before the rule ships."
```

### finding: tool-executor-stream-no-expiry-recheck-deadline-or-queue-bound

<!-- provenance: Fable:A2-017 -->

```yaml
finding_id: U2-017
category: security
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/router/src/contextunity/router/service/mixins/stream.py
  - services/router/src/contextunity/router/service/stream_executors.py
  - services/router/src/contextunity/router/service/interceptors.py
locations:
  - services/router/src/contextunity/router/service/mixins/stream.py:63
  - services/router/src/contextunity/router/service/mixins/stream.py:76
  - services/router/src/contextunity/router/service/mixins/stream.py:201
  - services/router/src/contextunity/router/service/stream_executors.py:82
  - services/router/src/contextunity/router/service/interceptors.py:43
summary: "ToolExecutorStream has an empty RPC permission (identity only), so any valid token can open the stream and hold it without sending executor_ready: the sender loops on a 30 second keepalive with no handshake deadline. After executor_ready the token's exp, revoke_token and revoke_all epoch are never re-evaluated, so a revoked or expired project executor keeps receiving federated tool calls and their arguments until it disconnects. The send queue is asyncio.Queue() with no maxsize. P-005 owns only the per-token concurrent-stream cap."
remediation: "Close streams at token exp, recheck revocation on the keepalive tick, require executor_ready within a deadline, and bound the queue."
lint_guard:
  kind: not_lintable
  detail: "Time- and revocation-dependent behavior; guard with an in-process test in tests/integration_inproc/test_router_stream_executors_inproc.py asserting a revoked or expired token stream is closed."
```

### finding: router-execute-inherits-shield-secrets-read

<!-- provenance: Fable:A2-018 -->

```yaml
finding_id: U2-018
category: security
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/permissions/inheritance.py
  - services/shield/src/contextunity/shield/service/interceptors.py
  - services/shield/src/contextunity/shield/service/handlers/secrets.py
locations:
  - packages/core/src/contextunity/core/permissions/inheritance.py:34
  - packages/core/src/contextunity/core/permissions/inheritance.py:37
  - services/shield/src/contextunity/shield/service/handlers/secrets.py:87
  - services/shield/src/contextunity/shield/service/handlers/secrets.py:102
  - services/shield/src/contextunity/shield/service/handlers/secrets.py:215
summary: "Permissions.ROUTER_EXECUTE expands to SHIELD_SECRETS_READ, so a token holding only router:execute satisfies the coarse shield:secrets:read check of GetSecret and ListSecrets. require_secret_access narrows only prompt paths (agent_id node check) and */api_keys/* (exact permission); every other path in the tenant is readable, and ListSecrets with an empty prefix returns all secret paths and tags of the tenant. S-001 S1 reworks handler isolation by project; the inheritance edge in Core is not in its scope."
remediation: "Remove SHIELD_SECRETS_READ from the ROUTER_EXECUTE expansion and grant it to attenuated node tokens only."
lint_guard:
  kind: not_lintable
  detail: "Permission-table semantics; guard with a matrix test in packages/core/tests/test_permissions.py asserting router:execute does not expand to any shield:secrets:* permission."
```

### finding: platform-hmac-root-secret-has-no-minimum-length

<!-- provenance: Fable:A2-020 -->

```yaml
finding_id: U2-019
category: security
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/config/models.py
  - packages/core/src/contextunity/core/auth_posture.py
  - packages/core/src/contextunity/core/security/backend_resolver.py
locations:
  - packages/core/src/contextunity/core/config/models.py:120
  - packages/core/src/contextunity/core/auth_posture.py:60
  - packages/core/src/contextunity/core/auth_posture.py:67
summary: "platform_secret (CU_PLATFORM_SECRET) is accepted after strip() at any non-empty length and becomes the HMAC signing and verification key for every project_id on the no-Shield and local-platform path. A short operator-chosen value makes all platform tokens forgeable by offline guessing against one captured token. S-003 S8 covers only Shield reset_hmac."
remediation: "Reject secrets under 32 bytes at config load (fail closed)."
lint_guard:
  kind: not_lintable
  detail: "Value-length validation; guard with a config validation test in packages/core/tests/test_auth_posture.py rejecting a secret shorter than the minimum."
```

### finding: tenant-id-grammar-allows-composite-key-delimiters

<!-- provenance: Fable:A2-022 -->

```yaml
finding_id: U2-020
category: security
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/tenant_policy.py
  - services/worker/src/contextunity/worker/workflow_rpcs.py
  - services/worker/src/contextunity/worker/service.py
  - services/worker/src/contextunity/worker/engines/temporal_engine.py
  - services/router/src/contextunity/router/modules/tools/redis_memory.py
locations:
  - packages/core/src/contextunity/core/tenant_policy.py:36
  - packages/core/src/contextunity/core/tenant_policy.py:46
  - services/worker/src/contextunity/worker/workflow_rpcs.py:135
  - services/worker/src/contextunity/worker/service.py:161
  - services/worker/src/contextunity/worker/engines/temporal_engine.py:192
  - services/router/src/contextunity/router/modules/tools/redis_memory.py:94
summary: "validate_tenant_id rejects only empty values and a non-reserved leading underscore, so ':' and '/' are legal. With tenants 'a' and 'a:b' provisioned, tenant 'a' session 'b:x' addresses the same Redis key as tenant 'a:b' session 'x', and the Worker prefix check f'{tenant_id}:{project_id}:' matches workflow ids owned by a colon-bearing tenant. The colon guard exists only in register_schedules (temporal_engine.py:192). Precondition: an operator provisions a tenant id that contains a delimiter."
remediation: "Enforce one strict delimiter-free identifier regex forbidding ':', '/', and '..' on tenant_id (and on execution trace artifact IDs per the sibling artifact-path finding; do NOT reuse the currently permissive _SAFE_ID_PATTERN in execution_trace_artifacts.py), and verify rejection in both token parsing and tenant-scoped key/file builders."
lint_guard:
  kind: not_lintable
  detail: "Identifier grammar; guard with a contract test in packages/core/tests/test_tenant_boundaries.py rejecting ':' and '/' in tenant ids."
```

### finding: shield-session-token-copies-caller-asserted-claims

<!-- provenance: Fable:A2-023 -->

```yaml
finding_id: U2-021
category: security
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/shield/src/contextunity/shield/service/handlers/pki_session.py
  - services/brain/src/contextunity/brain/service/helpers.py
locations:
  - services/shield/src/contextunity/shield/service/handlers/pki_session.py:211
  - services/shield/src/contextunity/shield/service/handlers/pki_session.py:212
  - services/shield/src/contextunity/shield/service/handlers/pki_session.py:213
  - services/shield/src/contextunity/shield/service/handlers/pki_session.py:41
  - services/shield/src/contextunity/shield/service/handlers/pki_session.py:43
  - services/brain/src/contextunity/brain/service/helpers.py:178
summary: "For a non-session parent, issue_session_token copies user_id, agent_id and user_namespace from the request body into the signed token. A project bootstrap caller chooses user_namespace='system', which Brain reads as system authority for system-tenant access once tenant scope allows (helpers.py:178), and agent_id='node:<project>:<node>', the only check that guards Shield prompt reads. _is_project_scoped_runtime_permission also admits the unscoped strings tools:register and stream:executor although its docstring states the permission is bound to the project."
remediation: "Derive namespace and agent_id server-side from project policy and require the project-scoped permission form."
lint_guard:
  kind: not_lintable
  detail: "Claim provenance at issuance; guard with an issuance contract test in services/shield/tests asserting requested user_namespace and agent_id are ignored for bootstrap callers."
```

### finding: brain-admin-reads-use-rls-wildcard-for-tenant-scoped-callers

<!-- provenance: Fable:A2-056 -->

```yaml
finding_id: U2-022
category: security
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/src/contextunity/brain/storage/postgres/_schema_rls.py
  - services/brain/src/contextunity/brain/storage/postgres/store/helpers.py
  - services/brain/src/contextunity/brain/storage/postgres/store/base.py
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py
locations:
  - services/brain/src/contextunity/brain/storage/postgres/_schema_rls.py:70
  - services/brain/src/contextunity/brain/storage/postgres/_schema_rls.py:93
  - services/brain/src/contextunity/brain/storage/postgres/store/helpers.py:151
  - services/brain/src/contextunity/brain/storage/postgres/store/base.py:146
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:113
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:186
summary: "Cross-tenant access is granted by setting app.current_tenant='*' under the same brain_app role used for tenant traffic; the BYPASSRLS role brain_admin is created and never assumed. Every admin store method opens admin_connection() even for a tenant-scoped admin:read caller, so isolation rests only on the optional 'if tenant_id:' WHERE clauses; one missing clause returns all tenants."
remediation: "Use tenant_connection for tenant-scoped admin reads and reserve the wildcard for callers whose resolved tenant is None."
lint_guard:
  kind: not_lintable
  detail: "Connection choice depends on the caller's resolved tenant; guard with a live RLS test in tests/integration_inproc/test_brain_rls_tenant_isolation_live.py that a tenant-scoped admin read cannot see another tenant when the WHERE clause is removed."
```

### finding: hmac-verifier-logs-attacker-controlled-kid

<!-- provenance: Fable:A2-058 -->

```yaml
finding_id: U2-023
category: security
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/signing/hmac.py
locations:
  - packages/core/src/contextunity/core/signing/hmac.py:71
  - packages/core/src/contextunity/core/signing/hmac.py:73
summary: "HmacBackend.verify logs the kid parsed from the presented token at WARNING before any signature check, so an unauthenticated caller writes arbitrary text into the service log on every request (log flooding and forged log content)."
remediation: "Log a fixed message, or a truncated hash of the kid."
lint_guard:
  kind: not_lintable
  detail: "Log content; guard with a caplog test in packages/core/tests/test_signing.py asserting the raw kid is absent."
```

### finding: shield-secret-writes-record-caller-supplied-created-by

<!-- provenance: Fable:A2-059 -->

```yaml
finding_id: U2-024
category: security
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/shield/src/contextunity/shield/service/handlers/secrets.py
  - services/shield/src/contextunity/shield/service/shield_service.py
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py
locations:
  - services/shield/src/contextunity/shield/service/shield_service.py:220
  - services/shield/src/contextunity/shield/service/shield_service.py:238
  - services/shield/src/contextunity/shield/service/shield_service.py:287
  - services/shield/src/contextunity/shield/service/shield_service.py:304
  - services/shield/src/contextunity/shield/service/handlers/secrets.py:167
  - services/shield/src/contextunity/shield/service/handlers/secrets.py:242
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:255
summary: "The live ShieldService.PutSecret and ShieldService.RotateSecret RPCs take created_by from the request payload (shield_service.py:220 and 287) and pass it to the backend (lines 238 and 304), so the author recorded and logged for a secret version (sqlite_store.py:255) is whatever the caller sends, not the verified token identity; secret-change history can name another principal. SecretsHandler.put_secret and rotate_secret (handlers/secrets.py:167 and 242) read created_by the same way; they have no production caller today and become the live path when S-001 task live-secret-auth-parity delegates the RPCs to SecretsHandler."
remediation: "Set created_by from the verified token in the one implementation that remains after S-001 live-secret-auth-parity consolidates the duplicate ShieldService and SecretsHandler secret methods; until then fix both copies."
lint_guard:
  kind: not_lintable
  detail: "Identity provenance; guard with a test on the live PutSecret and RotateSecret RPCs asserting created_by equals the verified token identity."
```

### finding: core-dlq-file-grows-without-bound-with-default-permissions

<!-- provenance: Fable:A2-060 -->

```yaml
finding_id: U2-025
category: reliability
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/dlq.py
  - services/router/src/contextunity/router/cortex/compiler/dlq0.py
  - services/worker/src/contextunity/worker/config.py
locations:
  - packages/core/src/contextunity/core/dlq.py:40
  - packages/core/src/contextunity/core/dlq.py:41
  - packages/core/src/contextunity/core/dlq.py:49
  - services/router/src/contextunity/router/cortex/compiler/dlq0.py:22
  - services/worker/src/contextunity/worker/config.py:34
  - services/worker/src/contextunity/worker/config.py:163
summary: "LocalFileDlqWriter appends one JSONL record per failed node observation or memory injection with no size cap or rotation, and replay reads the whole file into memory (dlq.py:49). The directory and file use default modes although records carry request payload fragments."
remediation: "Cap size or rotate, stream on replay, and create the directory and file as 0700 and 0600."
lint_guard:
  kind: not_lintable
  detail: "File size and mode are run-time effects; guard with a unit test in packages/core/tests/test_dlq.py on the cap and the file mode."
```

### finding: router-register-manifest-auth-bypass-matches-by-suffix

<!-- provenance: Fable:A2-061 -->

```yaml
finding_id: U2-026
category: security
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/router/src/contextunity/router/service/interceptors.py
locations:
  - services/router/src/contextunity/router/service/interceptors.py:94
summary: "RouterPermissionInterceptor skips the permission check when the method name ends with '/RegisterManifest'. Any service method named RegisterManifest registered on the Router server skips the interceptor; Shield uses an exact fully-qualified frozenset for the same purpose. Not exploitable with the current single servicer; it fails open when a second service is added."
remediation: "Compare against the exact fully-qualified method name."
lint_guard:
  kind: planned_rule
  detail: "Expressible as '$METHOD.endswith($SUFFIX)' in service interceptor modules; 1 live site, deferred because the selector must name the interceptor files of all five services."
```

### finding: masking-store-ungated-plaintext-fallback-and-write-only-audit

<!-- provenance: Fable:A2-069 -->

```yaml
finding_id: U2-027
category: security
severity: low
status: active
discovered_at: "2026-12-31"
owner_spec: R-104
owner_task: execution-admission-fail-closed
affected_paths:
  - services/router/src/contextunity/router/cortex/shadower/masking/store.py
  - services/router/src/contextunity/router/cortex/utils/pii.py
locations:
  - services/router/src/contextunity/router/cortex/shadower/masking/store.py:116
  - services/router/src/contextunity/router/cortex/shadower/masking/store.py:135
  - services/router/src/contextunity/router/cortex/shadower/masking/store.py:378
  - services/router/src/contextunity/router/cortex/utils/pii.py:134
  - services/router/src/contextunity/router/cortex/utils/pii.py:150
summary: "MappingStore._default_encryption returns PlaintextBackend() on ImportError with no gate, while PiiSession gates the same fallback on privacy.allow_plaintext_pii and otherwise raises ConfigurationError. The only production constructor passes encryption explicitly, so the ungated path is reached by any future caller that omits the argument. shield_masking_audit rows are inserted (store.py:378) and never selected, and the production store is db_path=':memory:', so each audit row is discarded with its session although log_audit documents compliance traceability."
remediation: "Make encryption a required MappingStore argument (R-104 R19) and remove the audit table or give it a durable sink."
lint_guard:
  kind: rule
  rules:
    - ARCH-ROUTER-PLAINTEXT-PII-BACKEND-GATED
  detail: "Warn ratchet on PlaintextBackend(...) under services/router/src outside the privacy gate owner cortex/utils/pii.py; 1 live hit (store.py:135)."
```

## Correctness, Concurrency & Reliability Findings

### finding: brain-embedding-pending-limit-race

<!-- provenance: Astra:brain-embedding-pending-limit-race -->

```yaml
finding_id: U2-028
category: concurrency
severity: high
status: active
discovered_at: "2026-12-31"
owner_task: synapse-blackboard-and-embedding-integrity
owner_spec: B-002
affected_paths:
  - services/brain/src/contextunity/brain/service/handlers/embedding.py
  - services/brain/src/contextunity/brain/storage/postgres/store/embedding_jobs.py
  - services/brain/src/contextunity/brain/storage/sqlite/embedding_jobs.py
locations:
  - services/brain/src/contextunity/brain/storage/postgres/store/embedding_jobs.py:61
  - services/brain/src/contextunity/brain/storage/postgres/store/embedding_jobs.py:102
  - services/brain/src/contextunity/brain/storage/postgres/store/embedding_jobs.py:113
  - services/brain/src/contextunity/brain/storage/sqlite/embedding_jobs.py:104
  - services/brain/src/contextunity/brain/storage/sqlite/embedding_jobs.py:140
  - services/brain/src/contextunity/brain/storage/sqlite/embedding_jobs.py:150
  - services/brain/src/contextunity/brain/service/handlers/embedding.py:136
summary: "Two different cells for one tenant read limit minus one before either insert, then both commit. PostgreSQL uses separate transactions; SQLite counts before its write transaction across processes. B12 names this race but its task scope at B-002:130-135 omits both enqueue files."
remediation: "Serialize tenant capacity check plus admission and requeue; include both enqueue owners."
lint_guard:
  kind: not_lintable
  detail: "Transaction isolation / tenant advisory locking race; verify by racing two real PostgreSQL connections and two SQLite processes at one remaining pending slot."
```

### finding: core-grpc-cancel-bypasses-drain

<!-- provenance: Astra:core-grpc-cancel-bypasses-drain -->

```yaml
finding_id: U2-029
category: reliability
severity: high
status: active
discovered_at: "2026-12-31"
owner_spec: P-311
owner_task: core-grpc-drain-bulkhead-and-health-probes
affected_paths:
  - packages/core/src/contextunity/core/grpc_utils.py
locations:
  - packages/core/src/contextunity/core/grpc_utils.py:531
  - packages/core/src/contextunity/core/grpc_utils.py:538
  - packages/core/src/contextunity/core/grpc_utils.py:540
  - packages/core/src/contextunity/core/grpc_utils.py:574
  - services/brain/src/contextunity/brain/service/server.py:143
summary: "Cancelling Brain serve while waiting cancels the shutdown task before the cleanup scope. Its global event, runtime handle and live heartbeat remain in a continuing loop; server.stop is never called."
remediation: "Own signal registration and wait inside cancellation-safe teardown, preserving cancellation after drain."
lint_guard:
  kind: not_lintable
  detail: "Cancellation-safe teardown ordering spans Core graceful_shutdown and service callers; verify by cancelling serve() in a persistent loop and asserting server stop, heartbeat cancellation, runtime handle removal, and _shutdown_events cleanup."
```

### finding: django-sync-tool-run-on-event-loop

<!-- provenance: Astra:django-sync-tool-run-on-event-loop -->

```yaml
finding_id: U2-030
category: concurrency
severity: high
status: completed
discovered_at: "2026-12-31"
verified_in: "P-310 (django-async-dispatcher-and-outcome-contract): async dispatch and MCP run sync tools through thread-sensitive sync_to_async and await async tools natively, while sync dispatch calls sync tools directly on the caller's thread; test_dispatcher_async_and_lifespan.py verifies this with a sync tool that queries a Django database connection."
owner_spec: P-310
owner_task: django-async-dispatcher-and-outcome-contract
affected_paths:
  - packages/django/src/contextunity/django/tools/dispatcher.py
  - packages/django/src/contextunity/django/tools/mcp_server.py
locations:
  - packages/django/src/contextunity/django/tools/dispatcher.py:43
  - packages/django/src/contextunity/django/tools/dispatcher.py:57
  - packages/django/src/contextunity/django/tools/mcp_server.py:267
  - packages/django/src/contextunity/django/tools/mcp_server.py:380
summary: "The dispatcher calls a synchronous toolkit function before inspecting awaitability. A sync Django ORM call raises SynchronousOnlyOperation even via invoke_sync; blocking sync work also stalls ASGI."
remediation: "Dispatch synchronous handlers through thread-sensitive sync_to_async; await asynchronous handlers normally."
lint_guard:
  kind: not_lintable
  detail: "Callable awaitability/wrapping is resolved at runtime; enforce with Django contract tests invoking an ORM-backed sync tool through both invoke_async and invoke_sync."
```

### finding: router-oversize-delivery-consumes-slot

<!-- provenance: Astra:router-oversize-delivery-consumes-slot -->

```yaml
finding_id: U2-031
category: concurrency
severity: high
status: active
discovered_at: "2026-12-31"
owner_task: runtime-resource-bounds
owner_spec: R-104
affected_paths:
  - services/router/src/contextunity/router/service/stream_executors.py
  - services/router/src/contextunity/router/cortex/compiler/node_executors/federated.py
locations:
  - services/router/src/contextunity/router/service/stream_executors.py:181
  - services/router/src/contextunity/router/service/stream_executors.py:214
  - services/router/src/contextunity/router/service/stream_executors.py:215
  - services/router/src/contextunity/router/service/stream_executors.py:216
  - services/router/src/contextunity/router/service/stream_executors.py:334
  - services/router/src/contextunity/router/cortex/compiler/node_executors/federated.py:221
summary: "Size rejection raises before finally owns the pending entry. Repeated oversize calls consume the project budget and reject valid deliveries. R7."
remediation: "Cover serialization and enqueue with the pending cleanup scope."
lint_guard:
  kind: not_lintable
  detail: "Try/finally boundary relative to pending map insertion and size validation is behavioral; enforce via R-104 R7 unit test at capacity 1."
```

### finding: router-restore-deletes-on-read-error

<!-- provenance: Astra:router-restore-deletes-on-read-error -->

```yaml
finding_id: U2-032
category: reliability
severity: high
status: active
discovered_at: "2026-12-31"
owner_task: registration-lifecycle-integrity
owner_spec: R-104
affected_paths:
  - services/router/src/contextunity/router/service/mixins/persistence.py
  - services/router/src/contextunity/router/service/registration_redis.py
locations:
  - services/router/src/contextunity/router/service/mixins/persistence.py:200
  - services/router/src/contextunity/router/service/mixins/persistence.py:225
  - services/router/src/contextunity/router/service/mixins/persistence.py:233
  - services/router/src/contextunity/router/service/mixins/persistence.py:246
  - services/router/src/contextunity/router/service/mixins/persistence.py:263
  - services/router/src/contextunity/router/service/mixins/persistence.py:274
  - services/router/src/contextunity/router/service/registration_redis.py:209
  - services/router/src/contextunity/router/service/registration_redis.py:233
summary: "A transient Redis GET timeout enters the replay error path. A successful subsequent delete erases both valid bundle and hash. Hash-match restore also deletes on read exceptions. R2."
remediation: "Preserve stored state on read/replay failure and report the error."
lint_guard:
  kind: not_lintable
  detail: "Astra's proposed AST rule matching only _remove_persisted_registration misses direct store.remove() calls at persistence.py:203,274; non-destructive restore on transient read/replay errors is cleaner to enforce via R-104 R2 unit tests."
```

### finding: router-serving-before-registry-restore

<!-- provenance: Astra:router-serving-before-registry-restore -->

```yaml
finding_id: U2-033
category: concurrency
severity: high
status: active
discovered_at: "2026-12-31"
owner_task: registration-lifecycle-integrity
owner_spec: R-104
affected_paths:
  - services/router/src/contextunity/router/service/server.py
  - services/router/src/contextunity/router/service/mixins/execution/helpers.py
locations:
  - services/router/src/contextunity/router/service/server.py:179
  - services/router/src/contextunity/router/service/server.py:191
  - services/router/src/contextunity/router/service/mixins/execution/helpers.py:114
  - services/router/src/contextunity/router/service/mixins/execution/helpers.py:116
summary: "During Redis restore the server already accepts RPCs and advertises SERVING. Execution of a persisted graph not yet replayed fails graph resolution. R9."
remediation: "Complete restore before accepting traffic."
lint_guard:
  kind: not_lintable
  detail: "Startup ordering between restore_registrations() and start_grpc_server() is behavioral and verified by an async barrier startup test per R-104 R9."
```

### finding: sdk-election-no-successor

<!-- provenance: Astra:sdk-election-no-successor -->

```yaml
finding_id: U2-034
category: reliability
severity: high
status: active
discovered_at: "2026-12-31"
owner_spec: P-311
owner_task: core-sdk-election-failover-and-bootstrap-isolation
affected_paths:
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py
  - packages/core/src/contextunity/core/sdk/bootstrap/election.py
  - packages/core/src/contextunity/core/sdk/bootstrap/preparation.py
  - packages/core/tests/sdk/test_election.py
  - packages/core/src/contextunity/core/sdk/bootstrap/helpers.py
  - packages/core/src/contextunity/core/sdk/client.py
locations:
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py:311
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py:314
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py:340
  - packages/core/src/contextunity/core/sdk/bootstrap/election.py:102
  - packages/core/src/contextunity/core/sdk/bootstrap/preparation.py:155
  - packages/core/tests/sdk/test_election.py:69
  - packages/core/src/contextunity/core/sdk/bootstrap/helpers.py:186
  - packages/core/src/contextunity/core/sdk/bootstrap/election.py:106
  - packages/core/src/contextunity/core/sdk/client.py:133
summary: "Two eligible Django workers bootstrap once. The loser returns before scheduling a contender. Owner exit frees the lock but leaves the survivor client-only with no executor stream. ADR-0020 section 2 requires successor election; the test manually reclaims."
remediation: "Keep cancellation-bound contention active on eligible standby runtimes until ownership or shutdown."
lint_guard:
  kind: not_lintable
  detail: "Multi-process autonomous failover invariant; verify by spawning two already-bootstrapped worker processes, killing the winner, and asserting autonomous standby takeover without re-calling bootstrap."
```

### finding: router-file-download-sync-http-and-sleep-freeze-loop

<!-- provenance: Fable:A2-003 | Carbon:AUD-002-025 -->

```yaml
finding_id: U2-035
category: concurrency
severity: high
status: active
discovered_at: "2026-12-31"
owner_spec: R-104
owner_task: router-outbound-ssrf-fault-spool-and-async-hardening
affected_paths:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/ingest.py
locations:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/ingest.py:176
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/ingest.py:229
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/ingest.py:264
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/ingest.py:92
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/ingest.py:99
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/ingest.py:56
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/ingest.py:74
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/ingest.py:80
summary: "async def _router_file_download_executor runs synchronous DNS resolution, http.client.HTTP(S)Connection downloads, and time.sleep retry backoffs directly on Router's asyncio event loop, freezing concurrent gRPC RPCs and streams for up to minutes."
remediation: "Offload _download_http_content via asyncio.to_thread (or migrate to async streaming httpx.AsyncClient preserving per-hop SSRF IP pinning) and replace time.sleep with await asyncio.sleep."
lint_guard:
  kind: rule
  rules:
    - ARCH-ASYNC-NO-BLOCKING-SLEEP
    - ARCH-NET-NO-RAW-HTTP-CONNECTION
  detail: "ARCH-ASYNC-NO-BLOCKING-SLEEP reports time.sleep(...) inside async def (1 live hit, ingest.py:264); the raw http.client rule covers the blocking connection (2 live hits). ARCH-ASYNC-NO-BLOCKING-SLEEP and ARCH-NET-NO-RAW-HTTP-CONNECTION flag blocking time.sleep and http.client.HTTP(S)Connection calls in async service runtimes."
```

### finding: router-sync-shield-rpcs-channel-leak-and-error-handler

<!-- provenance: Fable:A2-004 | Carbon:AUD-002-028 -->

```yaml
finding_id: U2-036
category: concurrency
severity: high
status: active
discovered_at: "2026-12-31"
owner_spec: R-104
owner_task: router-outbound-ssrf-fault-spool-and-async-hardening
affected_paths:
  - services/router/src/contextunity/router/modules/tools/security_tools.py
  - services/router/src/contextunity/router/service/shield_client.py
  - services/router/src/contextunity/router/service/shield_check.py
  - services/router/src/contextunity/router/service/mixins/introspection.py
  - services/router/src/contextunity/router/cortex/prompt_source.py
locations:
  - services/router/src/contextunity/router/modules/tools/security_tools.py:58
  - services/router/src/contextunity/router/modules/tools/security_tools.py:87
  - services/router/src/contextunity/router/modules/tools/security_tools.py:197
  - services/router/src/contextunity/router/service/shield_client.py:57
  - services/router/src/contextunity/router/service/shield_client.py:127
  - services/router/src/contextunity/router/service/shield_check.py:111
  - services/router/src/contextunity/router/service/shield_client.py:136
  - services/router/src/contextunity/router/service/shield_client.py:141
  - services/router/src/contextunity/router/service/mixins/introspection.py:139
  - services/router/src/contextunity/router/service/mixins/introspection.py:276
  - services/router/src/contextunity/router/cortex/prompt_source.py:90
summary: "shield_get_secret allocates a synchronous gRPC channel before _shield_metadata() (leaking the channel if metadata signing raises), omits RPC timeouts, and blocks Router's asyncio event loop inside IntrospectRegistrations (which also lacks @grpc_error_handler) and prompt resolution, alongside security_tools.py's unclosed create_channel_sync global used in async def shield_scan. Additional detail (A2-004): The async shield_scan tool calls _grpc_call, which makes a blocking unary call on a sync grpc.Channel with no timeout (security_tools.py:87). A Shield that accepts the connection and does not answer blocks the whole Router with no bound, and the fail-closed except at security_tools.py:205 is never reached. shield_get_secret (shield_client.py:57,127) builds a second sync channel per call and is called without thread offload from cortex/prompt_source.py:90, service/mixins/introspection.py:276 and modules/models/registry/main.py:352. Router therefore has three Shield stub builders with different lifetimes: a process-global sync stub that is never closed or invalidated, a per-call sync channel, and the cached aio channel in shield_check.py:111 that reconnects on URL change."
remediation: "Migrate Router Shield secret and scan calls to async grpc.aio channels with bounded deadlines and guaranteed closure, compute metadata before opening transient channels, and decorate IntrospectRegistrations with @grpc_error_handler. Use one Router-owned aio Shield stub (the shield_check.py channel) with an explicit timeout for Scan and GetSecret; remove the two sync builders."
lint_guard:
  kind: rule
  rules:
    - AUDIT-CONC-NO-SYNC-GRPC-CHANNEL-IN-ASYNC-SERVICES
  detail: "Warn ratchet on create_channel_sync(...) under services/router/src; 2 live hits (security_tools.py:58, shield_client.py:57). AUDIT-CONC-NO-SYNC-GRPC-CHANNEL-IN-ASYNC-SERVICES flags create_channel_sync usage inside async service runtime modules."
```

### finding: sync-redis-keys-discovery-blocks-async-pool-and-sdk-init

<!-- provenance: Fable:A2-007 | Carbon:AUD-002-027 -->

```yaml
finding_id: U2-037
category: concurrency
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/transport_pool.py
  - packages/core/src/contextunity/core/sdk/clients/_base.py
  - packages/core/src/contextunity/core/discovery/services.py
  - packages/core/src/contextunity/core/discovery/client.py
  - packages/core/src/contextunity/core/discovery/resolve.py
locations:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/transport_pool.py:95
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/transport_pool.py:120
  - packages/core/src/contextunity/core/sdk/clients/_base.py:116
  - packages/core/src/contextunity/core/discovery/services.py:373
  - packages/core/src/contextunity/core/discovery/services.py:375
  - packages/core/src/contextunity/core/discovery/client.py:72
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/transport_pool.py:76
  - packages/core/src/contextunity/core/discovery/resolve.py:48
  - packages/core/src/contextunity/core/discovery/client.py:39
summary: "When Brain uses the default localhost:50051 endpoint and CU_REDIS_URL is set, every await BrainTransportPool.acquire and async BaseServiceClient construction opens a synchronous SyncRedisClient, runs unbounded O(N) Redis KEYS (via discovery/client.py and discovery/services.py), and executes N blocking GET calls on the asyncio event loop."
remediation: "Replace unbounded reader.keys(pattern) / client.keys(pattern) in discovery/client.py and discovery/services.py with cursor-bounded SCAN + MGET, cache or offload async endpoint resolution off the event loop, and respect an explicitly configured localhost:50051 host without unnecessary Redis discovery probes."
lint_guard:
  kind: rule
  rules:
    - AUDIT-PERF-NO-REDIS-KEYS-COMMAND
  detail: "AUDIT-PERF-NO-REDIS-KEYS-COMMAND flags single-argument .keys(pattern) Redis KEYS calls across production modules (discovery/client.py:39 and discovery/services.py:375); non-blocking async endpoint discovery on the event loop is verified by unit tests in packages/core/tests/ and services/router/tests/."
```

### finding: router-shutdown-drain-order-and-cancelled-auto-extract

<!-- provenance: Fable:A2-011,A2-012 | Carbon:AUD-002-029 -->

```yaml
finding_id: U2-038
category: reliability
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/grpc_utils.py
  - services/router/src/contextunity/router/service/server.py
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/transport_pool.py
  - services/router/src/contextunity/router/cortex/memory/auto_extract_runtime.py
  - services/router/src/contextunity/router/service/shield_check.py
  - services/router/src/contextunity/router/modules/tools/redis_memory.py
locations:
  - packages/core/src/contextunity/core/grpc_utils.py:524
  - packages/core/src/contextunity/core/grpc_utils.py:548
  - packages/core/src/contextunity/core/grpc_utils.py:574
  - services/router/src/contextunity/router/service/server.py:226
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/transport_pool.py:154
  - services/router/src/contextunity/router/cortex/memory/auto_extract_runtime.py:128
  - services/router/src/contextunity/router/cortex/memory/auto_extract_runtime.py:131
  - services/router/src/contextunity/router/service/server.py:210
  - services/router/src/contextunity/router/cortex/memory/auto_extract_runtime.py:108
  - services/router/src/contextunity/router/service/shield_check.py:50
  - services/router/src/contextunity/router/modules/tools/redis_memory.py:30
summary: "graceful_shutdown runs before_stop() prior to await server.stop(grace=grace), tearing down FaultSpool, StreamExecutorManager, BrainTransportPool, and OTLP telemetry while gRPC intake is still live; drain_auto_extract_background_tasks has zero production callers and its done-callback raises unhandled CancelledError; and _shield_channel / _redis_provider are never closed. Additional detail (A2-011): graceful_shutdown runs before_stop while the gRPC server still accepts RPCs, then calls server.stop with a default grace of 2 seconds. Router _before_stop closes the Brain transport pool and telemetry first, so RPCs that arrive in that window fail against a closing pool. BrainTransportPool.close waits for active leases with no timeout (transport_pool.py:154) and runs before server.stop, the only step that cancels lease holders, so one stuck lease blocks shutdown until SIGKILL. Additional detail (A2-012): drain_auto_extract_background_tasks has no production caller: the only matches in services/router/src are its definition and three re-export lists; every caller is a test. Router _before_stop (server.py:210-236) closes the Brain transport pool and stops the server without awaiting the tracked tasks, so auto-extract jobs in flight at SIGTERM fail against a closed pool or end with the loop, and their extraction is lost."
remediation: "Stop gRPC intake and drain active RPCs (await server.stop(grace=...)) before tearing down downstream pools/spools/telemetry, await drain_auto_extract_background_tasks and guard completed.cancelled() in _done, and close _shield_channel and _redis_provider during shutdown. Stop accepting new RPCs first (configurable grace), then drain dependencies; put a timeout on the lease drain. Await the drain with a timeout in Router _before_stop before close_brain_transport_after_consolidation."
lint_guard:
  kind: rule
  rules:
    - dead_tails.phantom_tested
  detail: "Built-in rule reports auto_extract_runtime.py:131 as a production callable reachable only from tests; the finding closes when the hit disappears because server.py calls the drain."
```

### finding: router-unclosed-per-call-and-rotated-grpc-sdk-client-channels

<!-- provenance: Fable:A2-025,A2-050 | Carbon:AUD-002-026 -->

```yaml
finding_id: U2-039
category: architecture
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/router/src/contextunity/router/modules/tools/brain_memory_tools.py
  - services/router/src/contextunity/router/modules/tools/brain_trace_tools.py
  - services/router/src/contextunity/router/cortex/subagents/prompt_generator.py
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/client.py
  - services/router/src/contextunity/router/cortex/consolidation/service.py
  - services/router/src/contextunity/router/cortex/fault_spool.py
  - services/router/src/contextunity/router/core/memory.py
  - services/router/src/contextunity/router/modules/tools/brain_admin_tools.py
  - services/router/src/contextunity/router/modules/tools/__init__.py
  - services/router/src/contextunity/router/modules/models/runtime_gateway.py
  - services/router/src/contextunity/router/modules/providers/storage/brain.py
  - services/router/src/contextunity/router/cortex/subagents/spawner.py
  - services/router/src/contextunity/router/modules/grpc.py
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/worker.py
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/shield.py
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/memory.py
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/reflect.py
locations:
  - services/router/src/contextunity/router/modules/tools/brain_memory_tools.py:65
  - services/router/src/contextunity/router/modules/tools/brain_trace_tools.py:57
  - services/router/src/contextunity/router/cortex/subagents/prompt_generator.py:38
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/client.py:310
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/client.py:324
  - services/router/src/contextunity/router/cortex/consolidation/service.py:268
  - services/router/src/contextunity/router/cortex/fault_spool.py:254
  - services/router/src/contextunity/router/core/memory.py:39
  - services/router/src/contextunity/router/modules/tools/brain_admin_tools.py:54
  - services/router/src/contextunity/router/modules/tools/__init__.py:151
  - services/router/src/contextunity/router/modules/models/runtime_gateway.py:83
  - services/router/src/contextunity/router/modules/providers/storage/brain.py:47
  - services/router/src/contextunity/router/cortex/subagents/spawner.py:111
  - services/router/src/contextunity/router/cortex/subagents/spawner.py:112
  - services/router/src/contextunity/router/modules/grpc.py:31
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/worker.py:74
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/shield.py:39
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/memory.py:18
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/reflect.py:36
summary: "Per-execution and token-rotated SDK clients (BrainClient, WorkerClient, ShieldClient) across 13 Router modules allocate owned grpc.aio.Channel transports without calling await client.close() or closing evicted token-cache entries, leaking sockets and FDs. Additional detail (A2-025): Router constructs BrainClient at 12 call sites in 11 modules (the AST pattern BrainClient($$$ARGS) over services/router/src matches exactly the 12 cited lines; platform_tools/brain/client.py holds two). brain_memory_tools.py and brain_trace_tools.py carry the same module-global cache body; prompt_generator.py caches by tenant only with a service token. The three caches use different keys and token sources, and the two tool caches overwrite the previous client on every token change without closing it, so each distinct caller token for a tenant abandons one client. R-104 R16 covers signing at core/memory.py:39 and fault_spool.py:254 only. Additional detail (A2-050): The spawner caches one Worker client keyed by the last token. A different token builds a new WorkerClient with a new gRPC channel and drops the previous one without close(); channel teardown is left to garbage collection."
remediation: "Lease shared transports (such as BrainTransportPool) or close every owned per-call SDK client via async with / try-finally await client.close(), and close displaced clients on token rotation. Introduce one Router-owned Brain client factory (the transport pool already owns channel reuse) and route every construction through it. Share one Worker channel and bind the token per call, or close the replaced client."
lint_guard:
  kind: planned_rule
  detail: "Expressible as BrainClient($$$ARGS) confined to one owner module once that owner exists; today all 12 sites are peers, so the owner path must be chosen before the rule ships."
```

### finding: shield-sqlite-secret-store-sync-loop-and-non-atomic-writes

<!-- provenance: Carbon:AUD-002-002 | Astra:shield-rotation-split-commit,shield-sqlite-secret-rpc-blocks-loop -->

```yaml
finding_id: U2-040
category: concurrency
severity: high
status: completed
discovered_at: "2026-12-31"
verified_in: "S-003 (9e424e26): SqliteSecretStore put and rotate run in one BEGIN IMMEDIATE transaction on a worker thread, verified by test_secrets_sqlite.py; AUDIT-SHIELD-NO-SYNC-SQLITE-IN-ASYNC has 0 hits."
owner_spec: S-003
owner_task: secret-store-atomicity-and-admin-input
affected_paths:
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py
  - services/shield/src/contextunity/shield/service/shield_service.py
locations:
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:108
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:178
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:198
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:268
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:297
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:251
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:310
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:312
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:321
  - services/shield/src/contextunity/shield/service/shield_service.py:300
  - services/shield/src/contextunity/shield/service/shield_service.py:234
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:215
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:245
summary: "SqliteSecretStore executes synchronous sqlite3.connect and Fernet encryption directly inside async def get/put/list/rotate/delete methods on Shield's event loop, while put and rotate split SELECT MAX(version) and INSERT across non-atomic steps. Astra verification (shield-rotation-split-commit): Overlaps Carbon AUD-002-002 (sev=high, owner=S-003), which bundles non-atomic put/rotate together with event-loop blocking. Astra cleanly separates the split-commit rotation atomicity defect (in S-003 S7) from the event-loop blocking defect (Finding 13, not in S-003 S6/S7). Astra verification (shield-sqlite-secret-rpc-blocks-loop): Overlaps Carbon AUD-002-002 (which bundled this with non-atomic writes under owner=S-003). Astra rightly flags that S-003's current ACs do not actually require offloading secrets/sqlite_store.py off the event loop."
remediation: "Execute SqliteSecretStore put and rotate inside single IMMEDIATE SQLite transactions and offload synchronous SQLite and Fernet operations via asyncio.to_thread."
lint_guard:
  kind: rule
  rules:
    - AUDIT-SHIELD-NO-SYNC-SQLITE-IN-ASYNC
  detail: "Enforced at warn severity by AUDIT-SHIELD-NO-SYNC-SQLITE-IN-ASYNC in .acdd/lint/rules-audit.yaml."
```

### finding: router-mapping-store-unlocked-sqlite-and-token-collision

<!-- provenance: Carbon:AUD-002-030 -->

```yaml
finding_id: U2-041
category: concurrency
severity: high
status: active
discovered_at: "2026-12-31"
owner_spec: R-104
owner_task: router-outbound-ssrf-fault-spool-and-async-hardening
affected_paths:
  - services/router/src/contextunity/router/cortex/shadower/masking/store.py
locations:
  - services/router/src/contextunity/router/cortex/shadower/masking/store.py:143
  - services/router/src/contextunity/router/cortex/shadower/masking/store.py:221
  - services/router/src/contextunity/router/cortex/shadower/masking/store.py:238
  - services/router/src/contextunity/router/cortex/shadower/masking/store.py:242
summary: "MappingStore shares a single unlocked sqlite3.Connection(check_same_thread=False) across threads without synchronization, and concurrent get_or_create_token calls for identical (session_id, entity_type, real_value) fail deterministically after 10 token-generation retries because UNIQUE(session_id, entity_type, real_value_hash) rejects every retry."
remediation: "Serialize MappingStore SQLite access with per-operation connections or a threading.Lock offloaded via asyncio.to_thread, and handle sqlite3.IntegrityError in get_or_create_token via INSERT ... ON CONFLICT(session_id, entity_type, real_value_hash) DO NOTHING followed by SELECT token."
lint_guard:
  kind: not_lintable
  detail: "Unlocked cross-thread sqlite3.Connection sharing in MappingStore (unlike lock-guarded SqlitePrefs) and concurrent get_or_create_token UNIQUE-conflict handling are verified by multi-threaded unit tests in services/router/tests/unit/."
```

### finding: worker-temporal-client-race-and-cancelled-lock-leak

<!-- provenance: Carbon:AUD-002-031 -->

```yaml
finding_id: U2-042
category: concurrency
severity: high
status: active
discovered_at: "2026-12-31"
owner_spec: W-001
owner_task: durable-workflow-run-record-and-huey-parity
affected_paths:
  - services/worker/src/contextunity/worker/engines/temporal_engine.py
locations:
  - services/worker/src/contextunity/worker/engines/temporal_engine.py:47
  - services/worker/src/contextunity/worker/engines/temporal_engine.py:52
  - services/worker/src/contextunity/worker/engines/temporal_engine.py:238
  - services/worker/src/contextunity/worker/engines/temporal_engine.py:242
  - services/worker/src/contextunity/worker/engines/temporal_engine.py:249
summary: "TemporalEngine._get_client() initializes self._client without an asyncio.Lock (leaking duplicate Temporal clients on concurrent cold RPCs), and if task cancellation interrupts await delete_schedule_once during register_schedules rollback, execution aborts before release_registration_lock_once and permanently strands the durable registration lock schedule."
remediation: "Guard _get_client() with an asyncio.Lock and run await asyncio.shield(release_registration_lock_once(client, lock_id)) inside a dedicated finally block so schedule locks always release on rollback cancellation."
lint_guard:
  kind: not_lintable
  detail: "Concurrent _get_client() locking and cancellation-shielded registration lock release are guarded by services/worker/tests/."
```

### finding: django-asgi-lifespan-sync-callbacks-and-unbounded-reads

<!-- provenance: Carbon:AUD-002-038 -->

```yaml
finding_id: U2-043
category: reliability
severity: high
status: completed
discovered_at: "2026-12-31"
verified_in: "P-310 (django-asgi-wsgi-lifespan-and-bounded-reads and integration polish): bounded HTTP, ASGI, stdio and CLI reads, off-loop startup with a cached PreparedProject, lifespan forwarding and redacted -32603 callback errors; AUDIT-DJANGO-NO-UNBOUNDED-READ and AUDIT-DJANGO-STDIO-COUNTS-RAW-BYTES have 0 hits."
owner_spec: P-310
owner_task: django-asgi-wsgi-lifespan-and-bounded-reads
affected_paths:
  - packages/django/src/contextunity/django/asgi.py
  - packages/django/src/contextunity/django/client.py
  - packages/django/src/contextunity/django/tools/mcp_server.py
  - packages/django/src/contextunity/django/tools/cli.py
locations:
  - packages/django/src/contextunity/django/asgi.py:28
  - packages/django/src/contextunity/django/asgi.py:37
  - packages/django/src/contextunity/django/client.py:84
  - packages/django/src/contextunity/django/tools/mcp_server.py:113
  - packages/django/src/contextunity/django/tools/mcp_server.py:203
  - packages/django/src/contextunity/django/tools/mcp_server.py:233
  - packages/django/src/contextunity/django/tools/mcp_server.py:262
  - packages/django/src/contextunity/django/tools/mcp_server.py:284
  - packages/django/src/contextunity/django/tools/mcp_server.py:338
  - packages/django/src/contextunity/django/tools/cli.py:80
summary: "McpJsonRpcServer (_read_asgi_body, _Handler.do_POST, serve_stdio) and django/tools/cli.py buffer request payloads without any byte limit (OOM DoS); ContextUnityASGILifespan swallows downstream ASGI lifespan events and runs blocking prepare_project on the loop; contextunity_client() re-parses contextunity.project.yaml on every call; and handle_message_async runs sync resource/prompt callbacks on the ASGI loop without mapping unexpected exceptions to JSON-RPC -32603."
remediation: "Enforce configurable max_body_bytes across HTTP/ASGI/stdio/CLI inputs (returning HTTP 413 / JSON-RPC -32600), forward ASGI lifespan events and offload prepare_project + sync MCP callbacks via sync_to_async/asyncio.to_thread, map unexpected callback errors to redacted JSON-RPC -32603, and cache PreparedProject."
lint_guard:
  kind: rule
  rules:
    - AUDIT-DJANGO-NO-UNBOUNDED-READ
  detail: "AUDIT-DJANGO-NO-UNBOUNDED-READ flags reads without a size in packages/django. ASGI lifespan forwarding, sync_to_async callback safety, and manifest caching are guarded by unit tests in packages/django/tests/."
```

### finding: discovery-heartbeat-exits-when-registration-key-expires

<!-- provenance: Fable:A2-005 -->

```yaml
finding_id: U2-044
category: reliability
severity: high
status: active
discovered_at: "2026-12-31"
owner_spec: P-311
owner_task: core-discovery-scan-and-heartbeat-reclaim
affected_paths:
  - packages/core/src/contextunity/core/discovery/services.py
locations:
  - packages/core/src/contextunity/core/discovery/services.py:55
  - packages/core/src/contextunity/core/discovery/services.py:57
  - packages/core/src/contextunity/core/discovery/services.py:264
  - packages/core/src/contextunity/core/discovery/services.py:272
summary: "_REFRESH_REGISTRATION_LUA returns 0 both when another runtime owns the key and when the key is absent. Redis errors are caught and retried, but after the key has expired (an outage longer than the TTL, a Redis restart without persistence, FLUSH or eviction) the next successful refresh returns 0, the heartbeat logs 'fenced by newer runtime' and returns. The process keeps serving and is absent from discovery until it is restarted."
remediation: "Return distinct results for an absent key and a foreign owner; re-claim when the key is absent and exit only when a different runtime_id owns it."
lint_guard:
  kind: not_lintable
  detail: "Redis key state at run time decides the branch; guard with a heartbeat test in packages/core/tests/test_discovery.py that deletes the key between refreshes and asserts re-registration."
```

### finding: worker-temporal-pollers-not-restarted-after-failure

<!-- provenance: Fable:A2-006 | Astra:worker-temporal-sibling-pollers-outlive-supervision -->

```yaml
finding_id: U2-045
category: reliability
severity: high
status: active
discovered_at: "2026-12-31"
owner_spec: W-001
owner_task: durable-workflow-run-record-and-huey-parity
affected_paths:
  - services/worker/src/contextunity/worker/server.py
  - services/worker/src/contextunity/worker/core/worker.py
  - services/worker/tests/test_server_lifecycle.py
locations:
  - services/worker/src/contextunity/worker/server.py:87
  - services/worker/src/contextunity/worker/server.py:94
  - services/worker/src/contextunity/worker/core/worker.py:75
  - services/worker/src/contextunity/worker/core/worker.py:144
  - services/worker/src/contextunity/worker/server.py:19
  - services/worker/src/contextunity/worker/server.py:86
  - services/worker/tests/test_server_lifecycle.py:215
summary: "run_workers is attempted once. When Temporal is unreachable at boot, a schedule create fails, or one queue worker raises, _supervise_pollers logs, sets health NOT_SERVING and returns. The process, its gRPC server and its discovery heartbeat keep running with no pollers and nothing restarts them. asyncio.gather without return_exceptions (worker.py:144) leaves the other queue workers running as tasks that the shutdown hook no longer reaches, and a CancelledError not caused by shutdown is consumed at server.py:87. Astra verification (worker-temporal-sibling-pollers-outlive-supervision): Overlaps Fable A2-006 (sev=high). Astra adds three concrete details Fable missed: (1) a single unexpected normal return from one poller is hidden by gather until all pollers exit, (2) exact shutdown skip at server.py:19, and (3) test_server_lifecycle.py:215 masking the bug via wholesale run_workers monkeypatch. Fable A2-006 additionally covers lack of poller restart/backoff on startup/runtime failure."
remediation: "Retry run_workers with bounded backoff and exit non-zero when pollers cannot be restored; run the queue workers under a TaskGroup so one failure stops and drains the others."
lint_guard:
  kind: not_lintable
  detail: "Process lifecycle behavior; guard with a server lifecycle test in services/worker/tests where run_workers raises and serve() either retries or terminates."
```

### finding: brain-concurrent-identical-enqueue-violates-idempotency

<!-- provenance: Astra:brain-concurrent-identical-enqueue-violates-idempotency -->

```yaml
finding_id: U2-046
category: correctness
severity: medium
status: active
discovered_at: "2026-12-31"
owner_spec: B-002
owner_task: synapse-blackboard-and-embedding-integrity
affected_paths:
  - services/brain/src/contextunity/brain/storage/embedding_jobs.py
  - services/brain/src/contextunity/brain/storage/postgres/store/embedding_jobs.py
  - services/brain/src/contextunity/brain/storage/sqlite/embedding_jobs.py
locations:
  - services/brain/src/contextunity/brain/storage/postgres/store/embedding_jobs.py:94
  - services/brain/src/contextunity/brain/storage/postgres/store/embedding_jobs.py:113
  - services/brain/src/contextunity/brain/storage/postgres/_schema_cells_catalog.py:284
  - services/brain/src/contextunity/brain/storage/embedding_jobs.py:40
  - services/brain/src/contextunity/brain/storage/sqlite/_schema_core_catalog.py:242
  - services/brain/src/contextunity/brain/storage/sqlite/embedding_jobs.py:129
  - services/brain/src/contextunity/brain/storage/sqlite/embedding_jobs.py:150
summary: "Below capacity, concurrent identical requests both miss the existing job. The loser raises a unique constraint error instead of returning the winner with accepted=false. B-002 B12 addresses capacity, not duplicate replay."
remediation: "Include identity lookup in serialized admission or handle conflict and return the canonical row."
lint_guard:
  kind: not_lintable
  detail: "Concurrent idempotency conflict handling across PostgreSQL and SQLite; verify by racing identical enqueue requests on separate connections and asserting the same job_id with exactly one accepted=True."
```

### finding: core-bulkhead-free-slot-rejected

<!-- provenance: Astra:core-bulkhead-free-slot-rejected -->

```yaml
finding_id: U2-047
category: concurrency
severity: medium
status: active
discovered_at: "2026-12-31"
owner_spec: P-311
owner_task: core-grpc-drain-bulkhead-and-health-probes
affected_paths:
  - packages/core/src/contextunity/core/concurrency.py
locations:
  - packages/core/src/contextunity/core/concurrency.py:187
  - packages/core/src/contextunity/core/concurrency.py:196
  - services/brain/src/contextunity/brain/service/read_bulkhead.py:41
  - services/router/src/contextunity/router/cortex/brain_reads/bulkhead.py:61
summary: "With global=2, per-tenant=1 and both queues limited to 1, A runs and A2 waits. B is rejected as queue-full with a free execution slot and no runnable predecessor."
remediation: "Apply waiting capacity only to work needing a queue slot after dispatching eligible predecessors."
lint_guard:
  kind: not_lintable
  detail: "Scheduler state-machine fairness invariant; verify with a barrier test where A holds a slot, A2 fills max_queue=1, and B acquires the free global slot without error."
```

### finding: core-health-refresh-orphans-probes

<!-- provenance: Astra:core-health-refresh-orphans-probes -->

```yaml
finding_id: U2-048
category: concurrency
severity: medium
status: active
discovered_at: "2026-12-31"
owner_spec: P-311
owner_task: core-grpc-drain-bulkhead-and-health-probes
affected_paths:
  - packages/core/src/contextunity/core/service_health/reader.py
locations:
  - packages/core/src/contextunity/core/service_health/reader.py:223
  - packages/core/src/contextunity/core/service_health/reader.py:226
  - packages/core/src/contextunity/core/service_health/reader.py:307
  - packages/cli/src/contextunity/cli/tui/app.py:156
  - packages/cli/src/contextunity/cli/tui/app.py:191
  - packages/cli/src/contextunity/cli/service_health.py:84
summary: "A replacement TUI refresh cancels the old wait, not its tasks. Old probes continue outside the new semaphore and can consume the recovered transition before the visible read."
remediation: "Cancel and gather owned probes on every exit; apply history only for retained readings."
lint_guard:
  kind: not_lintable
  detail: "Structured cancellation of spawned probe tasks and atomic history-state updates are behavioral; verify by cancelling a blocked read() and asserting zero surviving probe tasks and a single visible 'recovered' transition."
```

### finding: django-asgi-acknowledges-failed-shutdown

<!-- provenance: Astra:django-asgi-acknowledges-failed-shutdown -->

```yaml
finding_id: U2-049
category: correctness
severity: medium
status: completed
discovered_at: "2026-12-31"
verified_in: "P-310 (django-asgi-wsgi-lifespan-and-bounded-reads): an unfinished runtime close gives lifespan.shutdown.failed on ASGI and RuntimeError on WSGI, verified by test_lifecycle.py; AUDIT-DJANGO-NO-DISCARDED-RUNTIME-SHUTDOWN has 0 hits."
owner_spec: P-310
owner_task: django-asgi-wsgi-lifespan-and-bounded-reads
affected_paths:
  - packages/django/src/contextunity/django/asgi.py
  - packages/django/src/contextunity/django/wsgi.py
locations:
  - packages/django/src/contextunity/django/asgi.py:49
  - packages/django/src/contextunity/django/asgi.py:50
  - packages/core/src/contextunity/core/sdk/client.py:422
  - packages/core/src/contextunity/core/sdk/client.py:534
  - packages/core/src/contextunity/core/sdk/client.py:532
  - packages/django/src/contextunity/django/wsgi.py:25
summary: "A timed-out SDK thread yields false, but the adapter still reports lifespan.shutdown.complete to the host. WSGI teardown (django/wsgi.py:25) likewise discards False from close_contextunity_runtimes() after Core has already cleared the runtime registry."
remediation: "Report shutdown.failed for an unsuccessful runtime drain."
lint_guard:
  kind: rule
  rules:
    - AUDIT-DJANGO-NO-DISCARDED-RUNTIME-SHUTDOWN
  detail: "Enforced at error severity by AUDIT-DJANGO-NO-DISCARDED-RUNTIME-SHUTDOWN in .acdd/lint/rules-audit.yaml."
```

### finding: forge-preferences-failed-commit-reused

<!-- provenance: Astra:forge-preferences-failed-commit-reused -->

```yaml
finding_id: U2-050
category: correctness
severity: medium
status: completed
discovered_at: "2026-12-31"
verified_in: "F-003 (0b09a114): SqlitePrefs uses a locked autocommit connection, so a failed save leaves no pending write, verified by the SQLITE_BUSY reopen proof in test_prefs_and_charts_honesty.py (0 hits on ARCH-FORGE-SQLITE-AUTOCOMMIT)."
owner_spec: F-003
owner_task: forge-prefs-rollback-and-honest-charts
affected_paths:
  - services/forge/src/contextunity/forge/dashboard/host.py
  - services/forge/src/contextunity/forge/dashboard/render.py
locations:
  - services/forge/src/contextunity/forge/dashboard/host.py:50
  - services/forge/src/contextunity/forge/dashboard/host.py:94
  - services/forge/src/contextunity/forge/dashboard/host.py:105
  - services/forge/src/contextunity/forge/dashboard/host.py:125
  - services/forge/src/contextunity/forge/dashboard/host.py:154
  - services/forge/src/contextunity/forge/dashboard/render.py:36
summary: "In rollback-journal mode a second connection holding a read transaction can make COMMIT return SQLITE_BUSY. The shared connection keeps the failed write transaction open. A later successful save commits the earlier failed save too."
remediation: "Rollback failed writes before releasing the lock and reusing the connection."
lint_guard:
  kind: rule
  rules:
    - ARCH-FORGE-SQLITE-AUTOCOMMIT
  detail: "Partial coverage: ARCH-FORGE-SQLITE-AUTOCOMMIT rejects implicit-transaction SQLite connections in Forge; services/forge/tests/dashboard/test_prefs_and_charts_honesty.py proves isolation after SQLITE_BUSY."
```

### finding: brain-server-unclosed-postgres-pool-and-unlocked-lazy-pool-init

<!-- provenance: Fable:A2-010 | Carbon:AUD-002-032 | Astra:brain-production-pool-not-closed -->

```yaml
finding_id: U2-051
category: reliability
severity: medium
status: active
discovered_at: "2026-12-31"
owner_spec: B-002
owner_task: brain-analytics-privacy-pool-and-pagination-parity
affected_paths:
  - services/brain/src/contextunity/brain/service/server.py
  - services/brain/src/contextunity/brain/storage/postgres/store/base.py
  - services/brain/src/contextunity/brain/service/brain_service.py
  - services/brain/src/contextunity/brain/service/composition.py
locations:
  - services/brain/src/contextunity/brain/service/server.py:60
  - services/brain/src/contextunity/brain/service/server.py:134
  - services/brain/src/contextunity/brain/storage/postgres/store/base.py:245
  - services/brain/src/contextunity/brain/service/server.py:39
  - services/brain/src/contextunity/brain/storage/postgres/store/base.py:79
  - services/brain/src/contextunity/brain/storage/postgres/store/base.py:99
  - services/brain/src/contextunity/brain/service/server.py:142
  - services/brain/src/contextunity/brain/service/brain_service.py:98
  - services/brain/src/contextunity/brain/service/composition.py:47
  - services/brain/src/contextunity/brain/storage/postgres/store/base.py:201
  - services/brain/src/contextunity/brain/storage/postgres/store/base.py:249
summary: "Brain serve() readies storage at startup (line 39) but never calls await brain.storage.close() in its shutdown finally block (line 134, abandoning psycopg_pool.AsyncConnectionPool workers and PostgreSQL sessions), and PostgresStoreBase._get_pool() constructs and opens self._pool without an asyncio.Lock. Astra verification (brain-production-pool-not-closed): Matched in both Fable A2-010 and Carbon AUD-002-032 (all sev=medium). Astra uniquely highlights the startup schema-failure leak path (ensure_ready() at server.py:39 opens the pool before the lifecycle try block) and distinguishes owned production storage from caller-injected composition storage. Carbon AUD-002-032 additionally reports unlocked lazy _get_pool() initialization."
remediation: "Guard PostgresStoreBase._get_pool() and close() with an asyncio.Lock and await brain.storage.close() in serve()'s finally block after gRPC server drain completes."
lint_guard:
  kind: not_lintable
  detail: "Absence of a call on one lifecycle path; guard with a serve() lifecycle test next to services/brain/tests/test_background_task_shutdown.py asserting storage.close is awaited once."
```

### finding: suppress-cancelled-error-and-dead-otlp-worker-respawn

<!-- provenance: Fable:A2-051 | Carbon:AUD-002-035 -->

```yaml
finding_id: U2-052
category: concurrency
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/grpc_utils.py
  - packages/core/src/contextunity/core/service_health/publisher.py
  - services/forge/src/contextunity/forge/app.py
  - services/router/src/contextunity/router/service/server.py
  - services/router/src/contextunity/router/service/mixins/stream.py
  - services/router/src/contextunity/router/modules/observability/otlp_profile.py
locations:
  - packages/core/src/contextunity/core/grpc_utils.py:560
  - packages/core/src/contextunity/core/service_health/publisher.py:185
  - services/forge/src/contextunity/forge/app.py:120
  - services/router/src/contextunity/router/service/server.py:223
  - services/router/src/contextunity/router/service/mixins/stream.py:92
  - services/router/src/contextunity/router/modules/observability/otlp_profile.py:459
  - services/router/src/contextunity/router/modules/observability/otlp_profile.py:323
  - services/router/src/contextunity/router/modules/observability/otlp_profile.py:451
summary: "Six shutdown/drain sites wrap awaited tasks in contextlib.suppress(..., asyncio.CancelledError), swallowing outer caller cancellation and breaking structured cancellation propagation; additionally ExporterProfilePipeline._ensure_worker checks only self._worker is None and never respawns an exited worker task. Additional detail (A2-051): Six production sites cancel a child task and await it under suppress(asyncio.CancelledError). The block cannot tell the child's CancelledError from a cancellation of the awaiting task, so a cancel that lands on this await is consumed and the caller keeps running. Brain serve() cancels shutdown_task, which can land on grpc_utils.py:561."
remediation: "Replace suppress(..., asyncio.CancelledError) with explicit try/except asyncio.CancelledError that re-raises whenever asyncio.current_task().cancelling() > 0, and check self._worker is None or self._worker.done() in _ensure_worker(). Await through asyncio.gather(task, return_exceptions=True), or re-raise when asyncio.current_task().cancelling() is non-zero as brain/service/_shutdown.py stop_owned_task does."
lint_guard:
  kind: rule
  rules:
    - AUDIT-CONC-NO-SUPPRESS-CANCELLED-ERROR
  detail: "AUDIT-CONC-NO-SUPPRESS-CANCELLED-ERROR flags all 7 live suppress(..., CancelledError) sites across production modules (including otlp_profile.py:451) in both suppress and contextlib.suppress spellings."
```

### finding: core-revocation-uncached-redis-and-cancel-swallow

<!-- provenance: Carbon:AUD-002-003 -->

```yaml
finding_id: U2-053
category: concurrency
severity: medium
status: active
discovered_at: "2026-12-31"
owner_spec: P-003
owner_task: token-verification-and-session-caching
affected_paths:
  - packages/core/src/contextunity/core/security/backend_resolver.py
locations:
  - packages/core/src/contextunity/core/security/backend_resolver.py:76
  - packages/core/src/contextunity/core/security/backend_resolver.py:166
  - packages/core/src/contextunity/core/security/backend_resolver.py:215
summary: "is_token_revoked builds a fresh unclosed redis.asyncio.from_url client/connection pool on every RPC and catches asyncio.CancelledError alongside TimeoutError to return True (reporting the token as revoked instead of propagating structured task cancellation, as tracked by P-003 AC K9)."
remediation: "Reuse a lifecycle-managed pooled redis.asyncio client across revocation lookups and re-raise asyncio.CancelledError in is_token_revoked instead of returning True."
lint_guard:
  kind: not_lintable
  detail: "Pooled Redis revocation reuse and asyncio.CancelledError propagation in is_token_revoked are guarded by packages/core/tests/security/."
```

### finding: worker-huey-volatile-task-dict-and-inline-reattach-race

<!-- provenance: Carbon:AUD-002-004 | Astra:AB12 -->

```yaml
finding_id: U2-054
category: concurrency
severity: high
status: active
discovered_at: "2026-12-31"
owner_spec: W-001
owner_task: durable-workflow-run-record-and-huey-parity
affected_paths:
  - services/worker/src/contextunity/worker/engines/huey_engine.py
  - services/worker/src/contextunity/worker/local.py
  - services/worker/src/contextunity/worker/workflow_rpcs.py
locations:
  - services/worker/src/contextunity/worker/engines/huey_engine.py:69
  - services/worker/src/contextunity/worker/engines/huey_engine.py:107
  - services/worker/src/contextunity/worker/engines/huey_engine.py:119
  - services/worker/src/contextunity/worker/engines/huey_engine.py:131
  - services/worker/src/contextunity/worker/engines/huey_engine.py:149
  - services/worker/src/contextunity/worker/local.py:40
  - services/worker/src/contextunity/worker/workflow_rpcs.py:96
  - services/worker/src/contextunity/worker/engines/huey_engine.py:68
  - services/worker/src/contextunity/worker/engines/huey_engine.py:160
summary: "HueyEngine stores every completed and failed workflow result in an unbounded in-memory self._tasks dict and checks self._tasks.get(workflow_id) before awaiting inline run_prepared_workflow without reserving an in-flight entry, racing duplicate dispatches. Astra verification (AB12): Overlaps Carbon AUD-002-004 (severity=medium, category=concurrency, owner=W-001). Carbon emphasizes unbounded _tasks memory growth and the concurrent inline reattach race; AB12 additionally cites local.py:40 (unused SqliteHuey injection), workflow_rpcs.py:96, and restart durability loss at huey_engine.py:160. Note minor owner_spec nuance: W-001 owners cover engines/ and workflow_rpcs.py, not local.py (which is only a caller context location). Fable has no matching finding."
remediation: "Replace volatile HueyEngine._tasks with CAS-versioned durable WorkflowRunRecord storage that reserves in-flight workflow IDs atomically before dispatch. (Candidate owner spec(s) W-001 do not cover all affected_paths; keep planned until scope is aligned or split.)"
lint_guard:
  kind: not_lintable
  detail: "Durable CAS workflow run-record persistence and idempotent reattach parity are guarded by services/worker/tests/test_durable_run_record.py."
```

### finding: brain-embedding-cache-loop-affinity-and-sticky-disable

<!-- provenance: Carbon:AUD-002-033 -->

```yaml
finding_id: U2-055
category: reliability
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/src/contextunity/brain/service/embeddings/cache.py
  - services/brain/src/contextunity/brain/service/embeddings/http.py
locations:
  - services/brain/src/contextunity/brain/service/embeddings/cache.py:66
  - services/brain/src/contextunity/brain/service/embeddings/cache.py:74
  - services/brain/src/contextunity/brain/service/embeddings/cache.py:102
  - services/brain/src/contextunity/brain/service/embeddings/cache.py:129
  - services/brain/src/contextunity/brain/service/embeddings/cache.py:168
  - services/brain/src/contextunity/brain/service/embeddings/http.py:53
summary: "EmbeddingCache shares one redis.asyncio client across ephemeral asyncio.run loops (tripping sticky _redis_available = False permanently on the first foreign-loop or transient error), omits socket_timeout, drops replaced Redis pools without aclose() on config refresh, and evicts oldest in-memory entries even when overwriting an existing key."
remediation: "Set bounded socket_timeout, bind Redis clients per active event loop with cooldown-based retry instead of sticky disablement, close displaced clients via aclose(), and evict only when key not in self._memory and len(self._memory) >= MEMORY_MAX_SIZE."
lint_guard:
  kind: not_lintable
  detail: "Cross-loop Redis affinity, transient error recovery, and LRU overwrite eviction are guarded by unit tests in services/brain/tests/."
```

### finding: router-redis-provider-unlocked-connect-and-pool-leak

<!-- provenance: Carbon:AUD-002-034 -->

```yaml
finding_id: U2-056
category: concurrency
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/router/src/contextunity/router/modules/providers/redis.py
locations:
  - services/router/src/contextunity/router/modules/providers/redis.py:87
  - services/router/src/contextunity/router/modules/providers/redis.py:93
  - services/router/src/contextunity/router/modules/providers/redis.py:103
  - services/router/src/contextunity/router/modules/providers/redis.py:110
summary: "RedisProvider.connect() assigns self._client before _await_redis_ping completes without an asyncio.Lock (exposing an unverified client to concurrent callers) and sets self._client = None on ping failure or cancellation without calling await client.aclose(), leaking the connection pool."
remediation: "Guard connect() and close() with an asyncio.Lock, keep the candidate redis.Redis instance local until ping succeeds, and close it via await candidate.aclose() on BaseException before clearing/raising."
lint_guard:
  kind: not_lintable
  detail: "Locked RedisProvider connection publication and failed-ping pool cleanup are guarded by concurrency unit tests in services/router/tests/."
```

### finding: core-sdk-bootstrap-latch-poisoning-and-global-clobber

<!-- provenance: Carbon:AUD-002-036 | Astra:sdk-standalone-failure-latches-success,AB01 -->

```yaml
finding_id: U2-057
category: concurrency
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/sdk/bootstrap/helpers.py
  - packages/core/src/contextunity/core/sdk/bootstrap/preparation.py
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py
  - packages/core/src/contextunity/core/sdk/bootstrap/loop.py
  - packages/core/src/contextunity/core/sdk/identity.py
  - packages/core/src/contextunity/core/sdk/client.py
  - packages/core/src/contextunity/core/sdk/bootstrap/client.py
  - services/worker/src/contextunity/worker/engines/temporal_engine.py
locations:
  - packages/core/src/contextunity/core/sdk/bootstrap/helpers.py:232
  - packages/core/src/contextunity/core/sdk/bootstrap/helpers.py:237
  - packages/core/src/contextunity/core/sdk/bootstrap/preparation.py:155
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py:144
  - packages/core/src/contextunity/core/sdk/bootstrap/loop.py:349
  - packages/core/src/contextunity/core/sdk/identity.py:83
  - packages/core/src/contextunity/core/sdk/client.py:124
  - packages/core/src/contextunity/core/sdk/bootstrap/helpers.py:222
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py:99
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py:147
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py:201
  - packages/core/src/contextunity/core/sdk/client.py:438
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py:271
  - packages/core/src/contextunity/core/sdk/identity.py:66
  - packages/core/src/contextunity/core/sdk/bootstrap/loop.py:246
  - packages/core/src/contextunity/core/sdk/bootstrap/loop.py:461
  - packages/core/src/contextunity/core/sdk/bootstrap/client.py:390
  - services/worker/src/contextunity/worker/engines/temporal_engine.py:237
summary: "bootstrap_standalone unconditionally sets _is_bootstrapped = True even when register_and_start fails and returns None under graceful_fallback=True (permanently poisoning retries); register_and_start and bootstrap_runtime_loop overwrite and re-read unlocked module-global identity across multi-project _ProjectRuntime loops; and _ProjectRuntime._submit raises RuntimeError when closed without closing the passed coroutine. Astra verification (sdk-standalone-failure-latches-success): Overlaps Carbon AUD-002-036 (sev=medium). Astra additionally notes the fix must distinguish failure (None under graceful_fallback=True) from successful foreground completion (background=False also returns None at api.py:375). Carbon AUD-002-036 also covers multi-project global identity clobbering and unclosed coroutine on closed _ProjectRuntime._submit. Astra verification (AB01): Carbon AUD-002-036 catches the same root architectural class (unlocked/process-global sdk/identity.py singletons clobbered across concurrent multi-project _ProjectRuntime loops), but cites get_required_services() (identity.py:83, loop.py:349) plus standalone latch poisoning. AB01 uniquely traces the higher-severity destructive impact via set_worker_bindings()/get_worker_bindings() -> mode='replace' schedule wipe in temporal_engine.py:237. Fable has no matching finding."
remediation: "Set _is_bootstrapped = True only after verified bootstrap success (failing closed by default), pass immutable per-runtime identity/signer state explicitly into bootstrap_runtime_loop while locking identity.py getters, and call coroutine.close() before raising in _ProjectRuntime._submit."
lint_guard:
  kind: rule
  rules:
    - AUDIT-SDK-BOOTSTRAP-NO-GLOBAL-WORKER-BINDINGS
  detail: "Enforced at warn severity by AUDIT-SDK-BOOTSTRAP-NO-GLOBAL-WORKER-BINDINGS in .acdd/lint/rules-audit.yaml."
```

### finding: cli-local-supervisor-blocking-reload-and-pipe-fd-leak

<!-- provenance: Carbon:AUD-002-037 | Astra:cli-supervisor-blocks-reload-and-shutdown -->

```yaml
finding_id: U2-058
category: concurrency
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/cli/src/contextunity/cli/local/supervisor.py
  - packages/cli/src/contextunity/cli/local/supervisor_process.py
  - packages/cli/src/contextunity/cli/watcher.py
locations:
  - packages/cli/src/contextunity/cli/local/supervisor.py:221
  - packages/cli/src/contextunity/cli/local/supervisor.py:247
  - packages/cli/src/contextunity/cli/local/supervisor_process.py:67
  - packages/cli/src/contextunity/cli/local/supervisor_process.py:88
  - packages/cli/src/contextunity/cli/local/supervisor_process.py:89
  - packages/cli/src/contextunity/cli/local/supervisor_process.py:43
  - packages/cli/src/contextunity/cli/local/supervisor_process.py:171
  - packages/cli/src/contextunity/cli/local/supervisor_process.py:207
  - packages/cli/src/contextunity/cli/watcher.py:122
  - packages/cli/src/contextunity/cli/local/supervisor.py:238
summary: "LocalSupervisor hot-reload and shutdown run synchronous terminate_process waits and time.sleep(0.5) directly on the supervisor asyncio event loop (stalling concurrent output readers for up to 9.5s per service) and never close old_proc.stdout pipe FDs. Astra verification (cli-supervisor-blocks-reload-and-shutdown): Overlaps Carbon AUD-002-037 (sev=medium). Astra additionally traces watcher.py:122 and explains the stdout pipe backpressure deadlock hazard at supervisor_process.py:43 causing children to miss the grace window; Carbon AUD-002-037 additionally identifies unclosed old_proc.stdout pipe FDs."
remediation: "Offload terminate_process via asyncio.to_thread, replace time.sleep(0.5) with await asyncio.sleep(0.5), await cancelled reader tasks, and close proc.stdout after child exit."
lint_guard:
  kind: not_lintable
  detail: "Non-blocking subprocess reload termination and stdout pipe FD cleanup are verified by packages/cli/tests/test_local_supervisor.py."
```

### finding: tool-executor-stream-abort-skips-unregister

<!-- provenance: Fable:A2-008 | Astra:router-registered-reader-abort-leaks-executor -->

```yaml
finding_id: U2-059
category: correctness
severity: high
status: completed
discovered_at: "2026-12-31"
verified_in: "P-309 (d4114185): ToolExecutorStream unregisters executor before await in finally and stream_reader unregisters on AbortError with queue-identity guard, verified by test_router_stream_executors_inproc.py."
owner_spec: P-309
owner_task: router-stream-auth-and-evidence-replay
affected_paths:
  - services/router/src/contextunity/router/service/mixins/stream.py
  - tests/integration_inproc/test_router_stream_executors_inproc.py
locations:
  - services/router/src/contextunity/router/service/mixins/stream.py:90
  - services/router/src/contextunity/router/service/mixins/stream.py:92
  - services/router/src/contextunity/router/service/mixins/stream.py:95
  - services/router/src/contextunity/router/service/mixins/stream.py:115
  - services/router/src/contextunity/router/service/mixins/stream.py:140
  - services/router/src/contextunity/router/service/mixins/stream.py:81
  - services/router/src/contextunity/router/service/mixins/stream.py:93
  - services/router/src/contextunity/router/service/mixins/stream.py:96
  - services/router/src/contextunity/router/service/mixins/stream.py:123
  - services/router/src/contextunity/router/service/stream_executors.py:166
summary: "A reader-side ctx.abort after registration (malformed message, executor instance mismatch) ends reader_task with grpc.aio.AbortError. The sender's finally block awaits reader_task under suppress(CancelledError) only, so AbortError leaves the block before manager.unregister and manager.untrack_stream run: the dead executor stays registered for the project and the tracked stream entry leaks. Second path: manager.register runs in the reader (stream.py:140), while the sender learns project_id only when it dequeues executor_registered (stream.py:81-83); a cancellation before that dequeue skips unregister the same way. This is a different defect from AUD-001 DEF-011, which covers the pre-auth abort at stream.py:64-69. Astra verification (router-registered-reader-abort-leaks-executor): Matches Fable A2-008 (sev=medium); Astra elevates to high (justified: permanently poisons the project's executor slot post-auth), cites stream_executors.py:166 (is_available), and highlights duplicate executor_ready (line 123). Fable A2-008 additionally identifies a second path where cancellation before sender dequeues executor_registered (lines 81-83) leaves project_id=None and skips unregister. Tangentially related to Fable A2-051 (outer-cancel suppression at stream.py:92)."
remediation: "Collect reader_task with asyncio.gather(return_exceptions=True) or nest the cleanup in try/finally so unregister and untrack always run; share project_id between reader and sender."
lint_guard:
  kind: not_lintable
  detail: "Exception-type flow across two tasks; guard with an in-process stream test in tests/integration_inproc/test_router_stream_executors_inproc.py that aborts after executor_ready and asserts the executor is unregistered and no stream is tracked."
```

### finding: discovery-registration-never-retried-after-boot-failure

<!-- provenance: Fable:A2-009 -->

```yaml
finding_id: U2-060
category: reliability
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/discovery/services.py
  - packages/core/src/contextunity/core/grpc_utils.py
locations:
  - packages/core/src/contextunity/core/discovery/services.py:246
  - packages/core/src/contextunity/core/discovery/services.py:254
  - packages/core/src/contextunity/core/grpc_utils.py:479
summary: "One failed PING or claim at boot makes register_service return None: no heartbeat task exists, so the service never registers for the life of the process, and start_grpc_server also skips the ServiceDegradationPublisher because heartbeat_task is None."
remediation: "Start the heartbeat task in every case and let it retry the first claim with backoff."
lint_guard:
  kind: not_lintable
  detail: "Run-time Redis availability; guard with a register_service test in packages/core/tests/test_discovery.py whose first claim fails and second succeeds."
```

### finding: brain-postgres-pool-has-no-statement-or-idle-timeouts

<!-- provenance: Fable:A2-013 -->

```yaml
finding_id: U2-061
category: reliability
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/src/contextunity/brain/storage/postgres/store/base.py
  - infrastructure/ansible/roles/postgres/tasks/main.yml
locations:
  - services/brain/src/contextunity/brain/storage/postgres/store/base.py:80
  - services/brain/src/contextunity/brain/storage/postgres/store/base.py:102
  - infrastructure/ansible/roles/postgres/tasks/main.yml:156
summary: "No statement_timeout, lock_timeout or idle_in_transaction_session_timeout is set: a sweep of services/brain, packages and infrastructure returns 0 matches, _configure_connection sets search_path only, and the Ansible postgres role creates brain_app with no role settings. A query that waits on a lock, or a handler stuck between statements, holds its pool connection with no bound; once max_size connections are held this way every other Brain RPC waits the 60 second pool timeout and fails."
remediation: "Set statement_timeout and idle_in_transaction_session_timeout in _configure_connection or as role settings, with a longer explicit budget for migration and enrichment paths."
lint_guard:
  kind: not_lintable
  detail: "Database session state; guard with a live-Postgres test in services/brain/tests/integration asserting SHOW statement_timeout on a pooled connection is non-zero."
```

### finding: tests-wall-clock-upper-bounds-outside-def-012

<!-- provenance: Fable:A2-014 -->

```yaml
finding_id: U2-062
category: reliability
severity: medium
status: completed
discovered_at: "2026-12-31"
verified_in: "P-309 (cee0efcc): replaced all remaining wall-clock upper-bound assertions across Shield, Router, and Core tests with structural bounds (0 hits on ARCH-TEST-NO-WALL-CLOCK-UPPER-BOUND)."
owner_spec: P-309
owner_task: test-hygiene-security-coverage-and-gate-lanes
affected_paths:
  - services/shield/tests/firewall/test_shield.py
  - services/shield/tests/firewall/test_firewall_evasion.py
  - services/router/tests/unit/tools/test_sql.py
  - services/router/tests/unit/cortex/test_brain_read_control_plane.py
  - packages/core/tests/sdk/test_sync_bridge.py
locations:
  - services/shield/tests/firewall/test_shield.py:172
  - services/shield/tests/firewall/test_firewall_evasion.py:90
  - services/router/tests/unit/tools/test_sql.py:69
  - services/router/tests/unit/cortex/test_brain_read_control_plane.py:470
  - packages/core/tests/sdk/test_sync_bridge.py:221
summary: "Five wall-clock upper-bound assertions of the AUD-001 DEF-012 class at sites DEF-012 does not list (latency_ms < 5.0, best-sample latency_ms < 1.0, elapsed < 0.3, monotonic delta < 0.08, monotonic delta < 1.0). Under CI load they fail with no code defect."
remediation: "Assert structure (deadline error raised, executor not finished) or move the latency budgets to the benchmark lane. No spec owns all five files yet: P-309 owners cover only test_brain_read_control_plane.py (line 470), which P-309 task test-hygiene-security-coverage-and-gate-lanes can fix beside DEF-012; the other four files are outside P-309 owners. Assign owner_spec only to a spec whose owners admit all five files (P-304 owns packages/, services/ and tests/), because the ratchet rule reaches 0 only when all five are fixed."
lint_guard:
  kind: rule
  rules:
    - ARCH-TEST-NO-WALL-CLOCK-UPPER-BOUND
  detail: "Warn ratchet over service, package, in-process and integration test zones; 5 live hits, exactly the five cited lines."
```

### finding: router-index-tool-task-has-no-strong-reference

<!-- provenance: Fable:A2-049 -->

```yaml
finding_id: U2-063
category: concurrency
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/router/src/contextunity/router/modules/tools/__init__.py
locations:
  - services/router/src/contextunity/router/modules/tools/__init__.py:54
summary: "'_ = loop.create_task(_async_index_tool(tool_instance))' keeps no strong reference, so the event loop can drop the task before it finishes and its exception is never retrieved. Reached only when router.brain_index_tools is on (default off)."
remediation: "Keep the task in a module-level set with a done-callback, as auto_extract_runtime._track_background_task does."
lint_guard:
  kind: rule
  rules:
    - ARCH-ASYNC-NO-DISCARDED-TASK
  detail: "Warn ratchet on '_ = <owner>.create_task(...)' and '_ = asyncio.ensure_future(...)'; 1 live hit."
```

### finding: grpc-error-handler-reclassifies-handler-abort

<!-- provenance: Fable:A2-052 -->

```yaml
finding_id: U2-064
category: correctness
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/grpc_error_decorators.py
  - services/shield/src/contextunity/shield/service/shield_service.py
  - services/shield/src/contextunity/shield/service/trace_artifact_authorization.py
locations:
  - packages/core/src/contextunity/core/grpc_error_decorators.py:62
  - packages/core/src/contextunity/core/grpc_error_decorators.py:65
  - packages/core/src/contextunity/core/grpc_error_decorators.py:78
  - packages/core/src/contextunity/core/grpc_error_decorators.py:132
  - services/shield/src/contextunity/shield/service/shield_service.py:154
  - services/shield/src/contextunity/shield/service/shield_service.py:321
  - services/shield/src/contextunity/shield/service/shield_service.py:52
  - services/shield/src/contextunity/shield/service/trace_artifact_authorization.py:35
summary: "Handlers wrapped by grpc_error_handler call context.abort themselves (Shield Scan, Encrypt, Decrypt, and the helpers _resolve_tenant_id and authorize_trace_artifact_binding). The wrapper passes through only grpc.RpcError, and grpc.aio.AbortError is not an RpcError (verified on grpcio 1.80.0: MRO AbortError, BaseError, Exception). The wrapper therefore classifies an intended denial as a handler failure, logs it at error level, and calls context.abort a second time. The client still receives the first status. The stream wrapper has the same shape at grpc_error_decorators.py:129-146."
remediation: "Re-raise grpc.aio.AbortError in both wrappers before classification."
lint_guard:
  kind: rule
  rules:
    - ARCH-GRPC-NO-ABORT-UNDER-ERROR-HANDLER
  detail: "Warn ratchet on 'await context.abort(...)' inside functions decorated with grpc_error_handler or grpc_stream_error_handler; 4 live hits in shield_service.py. Aborts in helpers called from a decorated handler (shield_service.py:52,67 and trace_artifact_authorization.py:35) are outside the decorator scope and are covered by the wrapper fix."
```

### finding: shield-pki-db-connections-not-closed-on-error-paths

<!-- provenance: Fable:A2-053 -->

```yaml
finding_id: U2-065
category: reliability
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/shield/src/contextunity/shield/db/pki.py
  - services/shield/src/contextunity/shield/db/core.py
locations:
  - services/shield/src/contextunity/shield/db/pki.py:63
  - services/shield/src/contextunity/shield/db/pki.py:89
  - services/shield/src/contextunity/shield/db/pki.py:112
  - services/shield/src/contextunity/shield/db/pki.py:139
  - services/shield/src/contextunity/shield/db/pki.py:161
  - services/shield/src/contextunity/shield/db/pki.py:185
  - services/shield/src/contextunity/shield/db/core.py:102
summary: "ShieldDB PKI methods close the connection on the success path only; create_project, delete_project, get_public_key and get_private_key use no try/finally or context manager. An error after the first INSERT (a locked database, or the IntegrityError from two concurrent create_project calls that both pass the SELECT at pki.py:64) leaves the connection and its open write transaction alive until the traceback is released, and the second creator gets a raw sqlite3 error, not ShieldPKIError."
remediation: "Wrap each method in contextlib.closing plus 'with conn:' so the transaction rolls back and the handle closes on every exit; map IntegrityError to ShieldPKIError."
lint_guard:
  kind: planned_rule
  detail: "Expressible as 'conn = self._conn()' under services/shield/.../db/ outside a with or try/finally block (13 assignment sites); the negative 'inside' selector needs calibration against db/policy.py and db/core.py before a count is trusted."
```

### finding: signal-handlers-installed-after-server-is-serving

<!-- provenance: Fable:A2-054 -->

```yaml
finding_id: U2-066
category: reliability
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/grpc_utils.py
  - services/router/src/contextunity/router/service/server.py
locations:
  - packages/core/src/contextunity/core/grpc_utils.py:463
  - packages/core/src/contextunity/core/grpc_utils.py:469
  - packages/core/src/contextunity/core/grpc_utils.py:532
  - services/router/src/contextunity/router/service/server.py:238
summary: "SIGTERM and SIGINT handlers are installed only when graceful_shutdown starts, after the server is serving and registered in discovery and, in Router, after the remaining startup steps before server.py:238. A SIGTERM in that window takes the default action: no before_stop hook, no heartbeat release, and the discovery row stays until its TTL expires. R-104 R9 reorders serve and restore; it does not move signal installation."
remediation: "Install the handlers before server.start() and have graceful_shutdown wait on the already-installed event."
lint_guard:
  kind: not_lintable
  detail: "Ordering relative to process signals; guard with a lifecycle test asserting a signal between start_grpc_server and graceful_shutdown still runs the release path."
```

## Contracts, Storage, Performance & Parity Findings

### finding: core-stub-runtime-floors

<!-- provenance: Astra:core-stub-runtime-floors -->

```yaml
finding_id: U2-067
category: platform
severity: high
status: active
discovered_at: "2026-12-31"
owner_spec: P-311
owner_task: core-packaging-floors-httpx-and-unit-matrices
affected_paths:
  - packages/core/pyproject.toml
locations:
  - packages/core/pyproject.toml:19
  - packages/core/src/contextunity/core/__init__.py:16
  - packages/core/src/contextunity/core/brain_pb2_grpc.py:8
  - packages/core/src/contextunity/core/brain_pb2_grpc.py:15
  - packages/core/src/contextunity/core/brain_pb2_grpc.py:19
  - packages/core/src/contextunity/core/brain_pb2.py:10
  - packages/core/src/contextunity/core/brain_pb2.py:14
  - packages/core/pyproject.toml:21
  - packages/core/src/contextunity/core/__init__.py:23
  - packages/core/src/contextunity/core/contextunit_pb2.py:14
  - packages/core/src/contextunity/core/router_pb2_grpc.py:8
  - packages/core/src/contextunity/core/router_pb2_grpc.py:20
summary: "Core metadata admits grpcio 1.79 with protobuf 6.31.1; eager import raises RuntimeError. Protobuf 4.25 also lacks the generated runtime_version API. P-205:95 covers upper bounds and lock majors, not minima."
remediation: "Align published minima with shipped gencode and import the wheel at the lower bounds."
lint_guard:
  kind: not_lintable
  detail: "Not expressible as pure ast_grep/forbid_dependency because it compares PEP 440 ranges in pyproject.toml against GRPC_GENERATED_VERSION and ValidateProtobufRuntimeVersion in generated *_pb2*.py files; enforce via a packaging contract test in tests/contracts/ and in scripts/compile_protos.py."
```

### finding: trace-v1-cost-dropped

<!-- provenance: Astra:trace-v1-cost-dropped -->

```yaml
finding_id: U2-068
category: contracts
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py
  - services/brain/src/contextunity/brain/storage/postgres/store/traces.py
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py
  - services/brain/src/contextunity/brain/storage/sqlite/traces.py
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py
  - services/forge/src/contextunity/forge/dashboard/pages/trace_view.py
  - services/router/src/contextunity/router/service/mixins/execution/execution_trace_finalization.py
  - services/brain/src/contextunity/brain/payloads/terminal_trace_steps.py
  - services/forge/src/contextunity/forge/dashboard/pages/specs.py
locations:
  - services/router/src/contextunity/router/service/mixins/execution/execution_trace_finalization.py:60
  - services/router/src/contextunity/router/service/mixins/execution/execution_trace_finalization.py:311
  - services/brain/src/contextunity/brain/storage/sqlite/traces.py:60
  - services/brain/src/contextunity/brain/storage/sqlite/traces.py:98
  - services/brain/src/contextunity/brain/storage/postgres/store/traces.py:72
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:111
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:114
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:118
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:567
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:575
  - services/forge/src/contextunity/forge/dashboard/pages/trace_view.py:95
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py:112
  - services/brain/src/contextunity/brain/payloads/terminal_trace_steps.py:47
  - services/forge/src/contextunity/forge/dashboard/pages/specs.py:189
summary: "One v1 trace with cost_micros=1000000 contributes $1 to detail but $0 to both aggregate cost fields on both backends. R-401:26,78 governs reconciliation, not these readers."
remediation: "Sum canonical integer micros and convert to dollars once; compare aggregate and detail."
lint_guard:
  kind: rule
  rules:
    - AUDIT-BRAIN-ANALYTICS-NO-LEGACY-TOTAL-COST
  detail: "Partial coverage: AUDIT-BRAIN-ANALYTICS-NO-LEGACY-TOTAL-COST guards SQLite Python reads (admin_analytics_ops.py:111); PostgreSQL SQL string queries (postgres/store/admin.py:567,575) require paired backend contract tests."
```

### finding: production-typing-cast-and-any-bypass-boundary-narrowing

<!-- provenance: Fable:A2-031 | Carbon:AUD-002-039 -->

```yaml
finding_id: U2-069
category: typing
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/src/contextunity/brain/storage/engram_operation_receipts.py
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_operation_receipts.py
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_resolution.py
  - services/brain/src/contextunity/brain/storage/postgres/store/graph_enrichment.py
  - services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_snapshot.py
  - services/brain/src/contextunity/brain/storage/sqlite/engram_resolution.py
  - services/brain/src/contextunity/brain/storage/sqlite/graph_enrichment.py
  - packages/core/src/contextunity/core/cell_source.py
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/generate.py
  - services/worker/src/contextunity/worker/schedules.py
  - services/forge/src/contextunity/forge/dashboard/jinja_env.py
locations:
  - services/brain/src/contextunity/brain/storage/engram_operation_receipts.py:114
  - services/brain/src/contextunity/brain/storage/engram_operation_receipts.py:125
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_operation_receipts.py:93
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_resolution.py:170
  - services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_snapshot.py:133
  - packages/core/src/contextunity/core/cell_source.py:91
  - packages/core/src/contextunity/core/cell_source.py:128
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/generate.py:253
  - services/worker/src/contextunity/worker/schedules.py:147
  - services/forge/src/contextunity/forge/dashboard/jinja_env.py:39
  - packages/core/src/contextunity/core/cell_source.py:176
  - services/brain/src/contextunity/brain/storage/postgres/store/graph_enrichment.py:9
  - services/brain/src/contextunity/brain/storage/postgres/store/graph_enrichment.py:480
  - services/brain/src/contextunity/brain/storage/sqlite/engram_resolution.py:113
  - services/brain/src/contextunity/brain/storage/sqlite/graph_enrichment.py:541
summary: "20 production cast(...) sites and typing.Any annotations across Core, Brain storage, Router, Forge, and Worker bypass runtime narrowing—including DB row decoders in engram_operation_receipts.py that erase Literal membership checks on persisted status and failure_code values. Additional detail (A2-031): 20 cast() call sites exist in production source although the repository type rule forbids cast(). In Brain storage, database text and raw driver rows are asserted to Literal and TypedDict types with no runtime check (cast(EngramOperationStatus, _required_text(row, 'status')), cast(OperationReceiptRow, row)): a status string outside the Literal or a row that lacks a key type-checks and fails later, away from the storage boundary. The only existing cast rule is scoped to core service_health."
remediation: "Replace every production cast(...) and typing.Any usage with runtime TypeGuard narrowing helpers or validated Pydantic/Literal checks that fail closed on corrupt values. Replace each cast with runtime narrowing (contextunity.core.narrowing or a typed row model) at the boundary where the value enters."
lint_guard:
  kind: rule
  rules:
    - AUDIT-TYPING-NO-CAST
  detail: "Warn ratchet on cast($TYPE, $VALUE) across all production zones; 20 live hits in 11 files. AUDIT-TYPING-NO-CAST flags typing.cast(...) calls across all 8 production package and service zones."
```

### finding: unmapped-registered-errors-and-raw-grpc-exception-echo

<!-- provenance: Fable:A2-015,A2-041 | Carbon:AUD-002-040 -->

```yaml
finding_id: U2-070
category: security
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/grpc_error_classification.py
  - packages/core/src/contextunity/core/grpc_error_decorators.py
  - services/router/src/contextunity/router/service/mixins/stream.py
  - services/router/src/contextunity/router/modules/models/types.py
  - services/router/src/contextunity/router/service/mixins/execution/agent_unary.py
  - packages/cli/src/contextunity/cli/feature_gates.py
  - services/router/src/contextunity/router/core/exceptions.py
  - services/shield/src/contextunity/shield/exceptions.py
  - services/brain/src/contextunity/brain/core/exceptions.py
  - services/brain/src/contextunity/brain/graph_enrichment/errors.py
locations:
  - packages/core/src/contextunity/core/grpc_error_classification.py:111
  - packages/core/src/contextunity/core/grpc_error_classification.py:113
  - packages/core/src/contextunity/core/grpc_error_classification.py:114
  - packages/core/src/contextunity/core/grpc_error_decorators.py:78
  - packages/core/src/contextunity/core/grpc_error_decorators.py:146
  - services/router/src/contextunity/router/service/mixins/stream.py:131
  - packages/core/src/contextunity/core/grpc_error_classification.py:18
  - packages/core/src/contextunity/core/grpc_error_classification.py:62
  - packages/core/src/contextunity/core/grpc_error_classification.py:77
  - services/router/src/contextunity/router/modules/models/types.py:322
  - services/router/src/contextunity/router/modules/models/types.py:330
  - services/router/src/contextunity/router/modules/models/types.py:338
  - services/router/src/contextunity/router/modules/models/types.py:358
  - services/router/src/contextunity/router/service/mixins/execution/agent_unary.py:173
  - packages/core/src/contextunity/core/grpc_error_classification.py:61
  - services/router/src/contextunity/router/core/exceptions.py:110
  - services/router/src/contextunity/router/modules/models/types.py:298
  - services/shield/src/contextunity/shield/exceptions.py:45
  - services/brain/src/contextunity/brain/core/exceptions.py:73
  - services/brain/src/contextunity/brain/core/exceptions.py:214
  - services/brain/src/contextunity/brain/graph_enrichment/errors.py:16
summary: "Over 20 @register_error codes (including ROUTER_VALIDATION_ERROR, ROUTER_MODEL_TIMEOUT/RATE_LIMIT/BUDGET_EXCEEDED, SHIELD_VALIDATION_ERROR/NOT_FOUND, BRAIN_CELL_EDGE_REVISION_CONFLICT, BRAIN_SYNAPSE_DECAY_DISABLED, and BRAIN_GRAPH_ENRICHMENT_*) are missing from _ERROR_CODE_MAP and collapse via _SERVICE_PREFIX_MAP to INTERNAL or FAILED_PRECONDITION, while classify_exception line 114 echoes raw str(exc) of unhandled internal exceptions to gRPC clients. Additional detail (A2-015): classify_exception returns str(exc) for any ValueError or PermissionError and f'Unexpected {type(exc).__name__}: {exc}' for every other unclassified exception, and the decorators send that text as the gRPC status detail. psycopg, Redis and OS errors (SQL fragments, hosts, file paths), KeyError contents and pydantic ValidationError text (a ValueError that embeds input_value) reach any authenticated caller. Additional detail (A2-041): _ERROR_CODE_MAP has no entry for ROUTER_MODEL_TIMEOUT, ROUTER_MODEL_RATE_LIMIT, ROUTER_MODEL_QUOTA_EXHAUSTED, ROUTER_MODEL_BUDGET_EXCEEDED or ROUTER_MODEL_AUTHENTICATION, so they resolve through the 'ROUTER' prefix to INTERNAL. ExecuteAgent re-raises graph failures under the error handler, so a provider rate limit, model timeout or exhausted GraphRun budget reaches the caller as gRPC INTERNAL; a client that branches on status cannot tell a retryable or budget condition from a server fault. The same gap makes BRAIN_SYNAPSE_DECAY_DISABLED and BRAIN_GRAPH_ENRICHMENT_DISABLED resolve to INTERNAL while their sibling *_DISABLED codes map to FAILED_PRECONDITION."
remediation: "Map every registered ContextUnityError code explicitly in _ERROR_CODE_MAP (or declare grpc_status on @register_error), return a generic client-safe 'Internal server error' message for unmapped non-ContextUnityError exceptions at line 114, and enforce 100% registry coverage in a contract test. Return a fixed message plus a correlation id for INTERNAL and for non-ContextUnityError ValueError; log the detail server-side only. Map each registered code explicitly (DEADLINE_EXCEEDED, RESOURCE_EXHAUSTED, UNAUTHENTICATED, FAILED_PRECONDITION)."
lint_guard:
  kind: not_lintable
  detail: "Data flow from exception text to the status detail; guard with a contract test in packages/core/tests/test_grpc_errors.py asserting the detail for an unclassified exception and for a pydantic ValidationError contains no exception text."
```

### finding: packaging-missing-py-typed-dead-deps-and-version-drift

<!-- provenance: Fable:A2-032,A2-068 | Carbon:AUD-002-044 -->

```yaml
finding_id: U2-071
category: platform
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/pyproject.toml
  - services/router/pyproject.toml
  - services/worker/pyproject.toml
  - services/shield/pyproject.toml
  - services/forge/pyproject.toml
  - packages/cli/pyproject.toml
  - packages/cli/src/contextunity/cli/__init__.py
  - services/router/src/contextunity/router/__init__.py
  - services/worker/src/contextunity/worker/__init__.py
  - packages/django/src/contextunity/django/tools/mcp_server.py
locations:
  - services/brain/pyproject.toml:16
  - services/router/pyproject.toml:16
  - services/worker/pyproject.toml:16
  - services/brain/pyproject.toml:20
  - services/brain/pyproject.toml:21
  - services/brain/pyproject.toml:22
  - services/brain/pyproject.toml:29
  - services/worker/pyproject.toml:23
  - services/router/pyproject.toml:32
  - services/brain/pyproject.toml:191
  - services/router/pyproject.toml:66
  - services/router/pyproject.toml:73
  - services/router/pyproject.toml:121
  - packages/cli/pyproject.toml:13
  - packages/cli/src/contextunity/cli/__init__.py:8
  - services/router/src/contextunity/router/__init__.py:35
  - services/worker/src/contextunity/worker/__init__.py:27
  - packages/django/src/contextunity/django/tools/mcp_server.py:135
summary: "Six non-Core workspace packages (brain, router, worker, cli, shield, forge) lack PEP 561 py.typed markers despite Typing :: Typed classifiers; brain/pyproject.toml pulls unimported langgraph/langchain-*/tomli/python-telegram-bot and targets nonexistent src/contextbrain in coverage; router/pyproject.toml extras pull peer contextunity-shield, sqlalchemy, and retired google-cloud-discoveryengine; and fallback __version__ / MCP server_version strings lag at 0.6.0 and 0.1.0 vs lockstep 0.6.1. Additional detail (A2-032): contextunity-brain, contextunity-router and contextunity-worker declare the 'Typing :: Typed' classifier but ship no py.typed file and no package-data entry for one; only packages/django has the marker. Per PEP 561, type checkers treat contextunity.brain, .router and .worker as untyped for any consumer while the package metadata claims Typed. AUD-001 DEF-018 covers packages/core only. Additional detail (A2-068): services/brain declares langgraph, langchain-core, langchain-community, joblib, tomli, click and python-dotenv, and no file under services/brain/src imports any of them; every Brain install resolves the LangGraph and LangChain stacks it never uses. Worker and Router carry further unused entries (Router pins search-provider packages for providers that are stubs, see A2-042). R-104 X6 covers the Router psycopg entries only."
remediation: "Ship py.typed in all typed workspace packages, prune unused/forbidden dependencies and fix Brain coverage source=['src/contextunity/brain'], and align fallback __version__ / MCP server_version constants to lockstep 0.6.1. Add py.typed and the package-data entry to each service distribution, or drop the classifier. Drop the unused entries and add a dependency-usage check to CI."
lint_guard:
  kind: not_lintable
  detail: "Wheel contents are not visible to AST or dependency rules; guard with a distribution contract test per package in tests/contracts, the same shape as test_core_testing_distribution_contract.py."
```

### finding: uuid-text-cast-index-bypasses-missing-indexes-and-n-plus-1

<!-- provenance: Fable:A2-039 | Carbon:AUD-002-046 | Astra:sqlite-trace-time-index-mismatch -->

```yaml
finding_id: U2-072
category: performance
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_history.py
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_dependency_reconciliation.py
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_source_grants.py
  - services/brain/src/contextunity/brain/storage/postgres/_schema_history_catalog.py
  - services/brain/src/contextunity/brain/storage/postgres/_schema_engrams.py
  - services/brain/src/contextunity/brain/storage/postgres/store/engrams.py
  - services/brain/src/contextunity/brain/storage/postgres/_schema_udb.py
  - services/brain/src/contextunity/brain/storage/sqlite/_schema_runtime_catalog.py
  - services/brain/src/contextunity/brain/storage/sqlite/_schema_core_catalog.py
  - services/brain/src/contextunity/brain/storage/sqlite/admin_trace_ops.py
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py
  - services/router/src/contextunity/router/cortex/shadower/masking/store.py
  - services/brain/src/contextunity/brain/storage/sqlite/_schema_graph_enrichment.py
  - services/brain/src/contextunity/brain/storage/sqlite/connection.py
  - services/forge/src/contextunity/forge/dashboard/pages/trace_pages.py
locations:
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:201
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:280
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_history.py:43
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_history.py:80
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_dependency_reconciliation.py:186
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_source_grants.py:572
  - services/brain/src/contextunity/brain/storage/postgres/_schema_history_catalog.py:75
  - services/brain/src/contextunity/brain/storage/postgres/_schema_engrams.py:11
  - services/brain/src/contextunity/brain/storage/postgres/store/engrams.py:365
  - services/brain/src/contextunity/brain/storage/postgres/_schema_udb.py:98
  - services/brain/src/contextunity/brain/storage/sqlite/_schema_runtime_catalog.py:153
  - services/brain/src/contextunity/brain/storage/sqlite/_schema_core_catalog.py:15
  - services/brain/src/contextunity/brain/storage/sqlite/admin_trace_ops.py:139
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:130
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:272
  - services/router/src/contextunity/router/cortex/shadower/masking/store.py:169
  - services/router/src/contextunity/router/cortex/shadower/masking/store.py:290
  - services/brain/src/contextunity/brain/storage/sqlite/admin_trace_ops.py:132
  - services/brain/src/contextunity/brain/storage/sqlite/admin_trace_ops.py:160
  - services/brain/src/contextunity/brain/storage/sqlite/_schema_graph_enrichment.py:298
  - services/brain/src/contextunity/brain/storage/sqlite/connection.py:153
  - services/forge/src/contextunity/forge/dashboard/pages/trace_pages.py:173
  - services/forge/src/contextunity/forge/dashboard/pages/trace_pages.py:176
summary: "Brain PostgreSQL casts UUID PKs via id::text / engram_id::text (bypassing PK B-tree indexes); debug_case_mitigations lacks a (tenant_id, case_id) FK index; SQLite blackboard lacks a ttl_until index and admin trace queries wrap created_at in Python UDF cu_utc(); Shield SqliteSecretStore.list scans all tenants and fetches every historical encrypted value_encrypted blob without a (tenant_id, path, version DESC) index; and Router MappingStore.resolve_all_tokens executes N+1 queries with zero indexes on shield_masking_audit. Additional detail (A2-039): Store SQL compares UUID columns as text ('id::text = %(trace_id)s', 'engram_id::text = %(engram_id)s', 'edge_id::text = ...') although execution_traces.id and engrams.engram_id are UUID primary keys and no expression index on ::text exists. A btree index on a uuid column cannot serve a predicate on column::text: get_trace_tenant (admin.py:280) has no other predicate and scans execution_traces per trace-detail lookup, and the engram lookups keep only the tenant_id prefix and filter every engram row of the tenant. Astra verification (sqlite-trace-time-index-mismatch): Overlaps Carbon AUD-002-046 (which broadly mentioned SQLite admin trace queries wrapping created_at in Python UDF cu_utc()). Astra uniquely identified the exact composite index definitions in _schema_graph_enrichment.py:302-303, connection.py:153, and Forge pagination caller trace_pages.py:173,176 demonstrating the index/ORDER BY mismatch."
remediation: "Bind typed UUID parameters against id / engram_id columns, add missing composite B-tree indexes on debug_case_mitigations, blackboard(ttl_until), secrets(tenant_id, path, version DESC), and shield_masking_audit(session_id), query latest secret metadata via SQL window/group projection omitting value_encrypted, compare normalized ISO-8601 UTC timestamps without UDF wrapping, and batch-resolve unique PII tokens. Bind the parameter as uuid (%(id)s::uuid) so the primary-key and tenant indexes apply."
lint_guard:
  kind: not_lintable
  detail: "No active rule kind inspects SQL text inside string literals; guard with a storage contract test that fails on '<uuid column>::text =' in store SQL."
```

### finding: pydantic-config-and-contract-models-use-permissive-extra-ignore

<!-- provenance: Fable:A2-067 | Carbon:AUD-002-042 | Astra:router-conductor-ignores-budget-typos -->

```yaml
finding_id: U2-073
category: contracts
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/router/src/contextunity/router/core/plugins.py
  - services/shield/src/contextunity/shield/secrets/models.py
  - services/router/src/contextunity/router/core/config/security.py
  - packages/core/src/contextunity/core/config/models.py
  - packages/core/src/contextunity/core/sdk/config.py
  - services/router/src/contextunity/router/core/config/models.py
  - services/router/src/contextunity/router/core/config/providers.py
  - services/router/src/contextunity/router/core/flow_manager.py
  - services/router/src/contextunity/router/modules/models/llm/types.py
  - services/router/src/contextunity/router/modules/protocols/a2a.py
  - services/router/src/contextunity/router/modules/protocols/a2ui.py
  - services/router/src/contextunity/router/modules/transformers/keyphrases.py
  - services/router/src/contextunity/router/modules/transformers/ner.py
  - services/brain/src/contextunity/brain/storage/postgres/models.py
  - services/brain/src/contextunity/brain/evaluators.py
  - services/brain/src/contextunity/brain/modules/intelligence/ner.py
  - services/router/src/contextunity/router/conductor/resolve.py
  - services/router/src/contextunity/router/conductor/runtime.py
  - services/router/src/contextunity/router/core/config/main.py
locations:
  - services/router/src/contextunity/router/core/plugins.py:41
  - services/shield/src/contextunity/shield/secrets/models.py:30
  - services/router/src/contextunity/router/core/config/security.py:10
  - packages/core/src/contextunity/core/config/models.py:37
  - packages/core/src/contextunity/core/config/models.py:105
  - packages/core/src/contextunity/core/config/models.py:307
  - packages/core/src/contextunity/core/sdk/config.py:62
  - services/router/src/contextunity/router/core/config/security.py:16
  - services/router/src/contextunity/router/core/config/models.py:30
  - services/router/src/contextunity/router/core/config/providers.py:13
  - services/router/src/contextunity/router/core/flow_manager.py:29
  - services/router/src/contextunity/router/modules/models/llm/types.py:55
  - services/router/src/contextunity/router/modules/protocols/a2a.py:14
  - services/router/src/contextunity/router/modules/protocols/a2ui.py:14
  - services/router/src/contextunity/router/modules/transformers/keyphrases.py:49
  - services/router/src/contextunity/router/modules/transformers/ner.py:176
  - services/brain/src/contextunity/brain/storage/postgres/models.py:14
  - services/brain/src/contextunity/brain/evaluators.py:24
  - services/brain/src/contextunity/brain/modules/intelligence/ner.py:16
  - services/router/src/contextunity/router/core/config/main.py:132
  - services/router/src/contextunity/router/core/config/main.py:155
  - services/router/src/contextunity/router/core/config/main.py:379
  - services/router/src/contextunity/router/core/config/models.py:269
  - services/router/src/contextunity/router/core/config/models.py:274
  - services/router/src/contextunity/router/conductor/resolve.py:103
  - services/router/src/contextunity/router/conductor/runtime.py:209
  - services/router/src/contextunity/router/conductor/runtime.py:231
summary: "29 C0/SDK configuration models across core/config, core/sdk/config, and router/core/config plus 6 Router flow/provider/transformer/protocol models (FlowConfig, BaseLLMProviderConfig, KeyphraseConfig, NERConfig, A2AMessage, A2UIWidget) set ConfigDict(extra='ignore'), while 5 Brain storage/domain BaseModel classes (postgres/models.py:14,20,40, evaluators.py:24, modules/intelligence/ner.py:16) omit extra='forbid', silently dropping misspelled security, TLS, provider, and contract fields instead of failing closed. Additional detail (A2-067): PluginManifest and both Shield secret models declare no model_config, and Router config models set extra='ignore'. Pydantic's default is extra=ignore: a plugin.yaml with a misspelled key (for example 'capabilites') loads with the default empty capability list and no error; the same applies to misspelled Router config keys. Astra verification (router-conductor-ignores-budget-typos): Overlaps Carbon AUD-002-042 (which sweeps 40 permissive extra='ignore' models including router/core/config/models.py) and Fable A2-067 (which broadly notes Router config extra='ignore' on security.py). Astra uniquely traces the concrete budget-enforcement failure path (models.py:269 -> resolve.py:103 -> runtime.py:209-211,231) where outer RouterConfig's extra='forbid' is defeated by ConductorSettings."
remediation: "Migrate configuration and domain BaseModel contracts to ConfigDict(extra='forbid', frozen=True), replacing SharedConfig.model_post_init in-place mutation and ServiceConfig extra-field pass-through with explicit section decomposition while keeping intentional read-side allowlist projections separate. Set extra='forbid' (and frozen=True where the model is a value object) on boundary models; keep 'ignore' only where documented as intended."
lint_guard:
  kind: rule
  rules:
    - AUDIT-CONFIG-NO-EXTRA-IGNORE
  detail: "AUDIT-CONFIG-NO-EXTRA-IGNORE flags ConfigDict(... extra='ignore' ...) across all package and service configuration modules (**/config.py and **/config/**; 29 live hits), excluding read-side allowlist projections such as TraceInspection by construction."
```

### finding: brain-analytics-wrong-security-key-and-sqlite-scan

<!-- provenance: Carbon:AUD-002-045 | Astra:sqlite-analytics-unbounded-materialization,trace-hour-bucket-parity,AB08 -->

```yaml
finding_id: U2-074
category: correctness
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/src/contextunity/brain/storage/postgres/store/traces.py
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py
  - services/brain/src/contextunity/brain/payloads/admin.py
  - services/brain/src/contextunity/brain/service/handlers/admin.py
  - services/brain/src/contextunity/brain/storage/sqlite/admin_ops.py
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py
  - services/brain/src/contextunity/brain/storage/postgres/store/helpers.py
  - services/forge/src/contextunity/forge/dashboard/pages/specs.py
  - services/brain/src/contextunity/brain/storage/sqlite/traces.py
  - services/forge/src/contextunity/forge/cli/status.py
  - services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_finalizer.py
locations:
  - services/brain/src/contextunity/brain/storage/postgres/store/traces.py:74
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:559
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:33
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:138
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:142
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:269
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py:101
  - services/brain/src/contextunity/brain/payloads/admin.py:115
  - services/brain/src/contextunity/brain/service/handlers/admin.py:285
  - services/brain/src/contextunity/brain/storage/sqlite/admin_ops.py:84
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:26
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:34
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:144
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:163
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:542
  - services/brain/src/contextunity/brain/storage/postgres/store/helpers.py:40
  - services/brain/src/contextunity/brain/storage/postgres/store/helpers.py:51
  - services/brain/src/contextunity/brain/storage/postgres/store/helpers.py:90
  - services/brain/src/contextunity/brain/storage/postgres/store/helpers.py:104
  - services/forge/src/contextunity/forge/dashboard/pages/specs.py:224
  - services/forge/src/contextunity/forge/dashboard/pages/specs.py:238
  - services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_finalizer.py:86
  - services/brain/src/contextunity/brain/storage/sqlite/traces.py:100
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:137
  - services/forge/src/contextunity/forge/cli/status.py:36
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:145
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:164
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:479
  - services/forge/src/contextunity/forge/dashboard/pages/specs.py:183
summary: "Trace persistence writes security_flags as {'codes': [...]}, whereas AdminGetAnalyticsSummary queries security_flags->'events' on both PostgreSQL and SQLite (permanently returning security_event_count = 0); additionally SQLite admin_analytics_ops loads all execution_traces rows into RAM without LIMIT, buckets traces_per_hour by '%H:%M' minute-of-day instead of truncated hours, and accepts bool in _int_field. Astra verification (sqlite-analytics-unbounded-materialization): Overlaps Carbon AUD-002-045 (which noted admin_analytics_ops.py:33 loads all execution_traces rows into RAM without LIMIT). Astra uniquely traced the full caller path from Forge builders.py:101 (omitting hours) through AsyncSqliteAdminOps (admin_ops.py:84-85), highlighting that this synchronous unbounded scan + JSON decode + timings.sort() runs directly on Brain's async gRPC event loop without thread offload. Astra verification (trace-hour-bucket-parity): Overlaps Carbon AUD-002-045 (which noted SQLite admin_analytics_ops.py:142 buckets by '%H:%M'). Astra caught TWO additional bugs Carbon missed: (1) SQLite's midnight chronological inversion from lexicographic `sorted(hour_counter.items())`, and (2) PostgreSQL's dead `isinstance(hour_val, datetime)` branch at admin.py:550 caused by helpers.py:90-91 pre-converting datetimes to ISO strings, causing cross-backend wire-format divergence. Astra verification (AB08): Overlaps Carbon AUD-002-045 (which bundles this with SQLite full-table scan and %H:%M bucketing). AB08 traces the end-to-end producer/consumer path (runtime_evidence_finalizer.py:86 -> handlers/admin.py:285 -> forge/cli/status.py:36) and adds the critical remediation nuance that routine informational codes ('auth:verified', 'shield:allowed', 'shield:disabled') are always written into 'codes', so only actual security event codes (e.g. 'shield:blocked') should be counted. Fable has no matching finding."
remediation: "Query security_flags->'codes' consistently across PostgreSQL and SQLite, push bounded SQL aggregations and hourly bucketing down into SQLite queries (matching date_trunc('hour', created_at)), consolidate PostgresAdminOps's 14 sequential queries, and reject isinstance(raw, bool) in _int_field."
lint_guard:
  kind: rule
  rules:
    - AUDIT-BRAIN-ANALYTICS-NO-LEGACY-SECURITY-EVENTS
    - AUDIT-BRAIN-SQLITE-HOUR-BUCKET-NO-MINUTES
  detail: "Partial coverage: AUDIT-BRAIN-ANALYTICS-NO-LEGACY-SECURITY-EVENTS and AUDIT-BRAIN-SQLITE-HOUR-BUCKET-NO-MINUTES guard the SQLite Python analytics path; PostgreSQL SQL string queries (postgres/store/admin.py:559) and unbounded fetchall() require paired backend tests."
```

### finding: django-tool-outcome-disagreement

<!-- provenance: Astra:django-tool-outcome-disagreement -->

```yaml
finding_id: U2-075
category: contracts
severity: medium
status: completed
discovered_at: "2026-12-31"
verified_in: "P-310 (django-async-dispatcher-and-outcome-contract): cu_tools and MCP share ToolOutcome with a strict boolean ok, verified by test_outcome_agreement_matrix; AUDIT-DJANGO-NO-UNTYPED-ENVELOPE-OK-BOOL has 0 hits."
owner_spec: P-310
owner_task: django-async-dispatcher-and-outcome-contract
affected_paths:
  - packages/django/src/contextunity/django/management/commands/cu_tools.py
  - packages/django/src/contextunity/django/tools/dispatcher.py
  - packages/django/src/contextunity/django/tools/mcp_server.py
locations:
  - packages/django/src/contextunity/django/tools/dispatcher.py:43
  - packages/django/src/contextunity/django/management/commands/cu_tools.py:135
  - packages/django/src/contextunity/django/management/commands/cu_tools.py:144
  - packages/django/src/contextunity/django/tools/mcp_server.py:83
  - packages/django/src/contextunity/django/tools/mcp_server.py:267
summary: "A tool returning {\"rows\":[]} passes the dispatcher. cu_tools call exits successfully, MCP emits isError=true for the same result. A string ok=\"false\" is treated as success."
remediation: "Define one validated outcome contract and use its boolean in both transports."
lint_guard:
  kind: rule
  rules:
    - AUDIT-DJANGO-NO-UNTYPED-ENVELOPE-OK-BOOL
  detail: "Enforced at error severity by AUDIT-DJANGO-NO-UNTYPED-ENVELOPE-OK-BOOL in .acdd/lint/rules-audit.yaml."
```

### finding: forge-chart-invented-outcomes

<!-- provenance: Astra:forge-chart-invented-outcomes -->

```yaml
finding_id: U2-076
category: domain_honesty
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/sdk/types.py
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py
  - services/forge/src/contextunity/forge/dashboard/routes.py
  - services/brain/src/contextunity/brain/payloads/terminal_trace.py
locations:
  - packages/core/src/contextunity/core/sdk/types.py:400
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:542
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:142
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py:213
  - services/forge/src/contextunity/forge/dashboard/routes.py:318
  - services/forge/src/contextunity/forge/dashboard/routes.py:335
  - services/brain/src/contextunity/brain/payloads/terminal_trace.py:49
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:164
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py:216
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py:217
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py:218
  - services/forge/src/contextunity/forge/dashboard/routes.py:320
summary: "A bucket containing only one failed trace produces completed=[1], failed=[0]. The API treats unclassified totals as success."
remediation: "Use outcome-grouped aggregates or publish only the measured count."
lint_guard:
  kind: rule
  rules:
    - AUDIT-FORGE-CHART-NO-HARDCODED-ZERO-OUTCOMES
  detail: "Partial coverage: AUDIT-FORGE-CHART-NO-HARDCODED-ZERO-OUTCOMES guards hardcoded zero appends in Forge builders.py:217-218; Brain status-grouped analytics queries require paired backend/API tests."
```

### finding: forge-rich-json-output

<!-- provenance: Astra:forge-rich-json-output -->

```yaml
finding_id: U2-077
category: ux_parity
severity: medium
status: completed
discovered_at: "2026-12-31"
verified_in: "F-003 (ef495660, 99234d61): all 8 Forge CLI commands write raw JSON to stdout through the shipped entrypoint, verified byte-exact by test_forge_cli_json.py (0 hits on AUDIT-CLI-NO-RICH-CONSOLE-PRINT-JSON-DUMPS)."
owner_spec: F-003
owner_task: forge-cli-raw-json-output
affected_paths:
  - services/forge/src/contextunity/forge/cli/conversations.py
  - services/forge/src/contextunity/forge/cli/debug_case.py
  - services/forge/src/contextunity/forge/cli/fault_spool.py
  - services/forge/src/contextunity/forge/cli/memory.py
  - services/forge/src/contextunity/forge/cli/status.py
  - services/forge/src/contextunity/forge/cli/traces.py
locations:
  - services/forge/src/contextunity/forge/cli/traces.py:13
  - services/forge/src/contextunity/forge/cli/traces.py:45
  - services/forge/src/contextunity/forge/cli/traces.py:87
  - services/forge/src/contextunity/forge/cli/status.py:13
  - services/forge/src/contextunity/forge/cli/status.py:31
  - services/forge/src/contextunity/forge/cli/memory.py:23
  - services/forge/src/contextunity/forge/cli/fault_spool.py:33
  - services/forge/src/contextunity/forge/cli/conversations.py:27
  - services/forge/src/contextunity/forge/cli/debug_case.py:64
  - services/forge/src/contextunity/forge/cli/debug_case.py:98
summary: "For a trace containing a string longer than the console width, Rich folds inside the quoted JSON string, inserting an invalid literal newline. Rich markup also interprets values like [bold]x[/bold] instead of preserving the bytes. Live-reproduced across 6 Forge CLI modules (traces, status, memory, fault_spool, conversations, debug_case): Rich strips [bold] markup and wraps long JSON strings with literal newlines."
remediation: "Write serialized JSON to stdout without Rich markup, highlighting or folding. Note: packages/cli commands using console.print(json.dumps(...), soft_wrap=True) also strip Rich [bold]-style markup and should adopt the same raw-stdout JSON discipline when updated."
lint_guard:
  kind: rule
  rules:
    - AUDIT-CLI-NO-RICH-CONSOLE-PRINT-JSON-DUMPS
  detail: "Enforced at error severity by AUDIT-CLI-NO-RICH-CONSOLE-PRINT-JSON-DUMPS in .acdd/lint/rules-audit.yaml."
```

### finding: postgres-trace-pagination-ties

<!-- provenance: Astra:postgres-trace-pagination-ties -->

```yaml
finding_id: U2-078
category: correctness
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py
  - services/brain/src/contextunity/brain/storage/sqlite/admin_trace_ops.py
  - services/forge/src/contextunity/forge/dashboard/pages/trace_pages.py
locations:
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:181
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:269
  - services/brain/src/contextunity/brain/storage/sqlite/admin_trace_ops.py:160
  - services/forge/src/contextunity/forge/dashboard/pages/trace_pages.py:176
summary: "Equal created_at values spanning page boundaries have no stable order in PostgreSQL. Separate OFFSET requests can repeat or omit tied rows on unchanged data; SQLite breaks ties by id."
remediation: "Order by the source timestamp and unique trace id on both backends."
lint_guard:
  kind: not_lintable
  detail: "SQL ORDER BY clauses live inside multiline Python f-strings where pure ast_grep patterns are brittle; enforce via a paired SQLite/PostgreSQL pagination tie-breaker contract test with identical timestamps."
```

### finding: worker-embedding-claim-state-erased

<!-- provenance: Astra:worker-embedding-claim-state-erased -->

```yaml
finding_id: U2-079
category: contracts
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/sdk/clients/brain/embedding.py
  - services/brain/src/contextunity/brain/service/handlers/embedding.py
  - services/worker/src/contextunity/worker/cli.py
  - services/worker/src/contextunity/worker/jobs/embedding_enrichment.py
  - services/worker/src/contextunity/worker/jobs/embedding_enrichment_runtime.py
locations:
  - services/brain/src/contextunity/brain/service/handlers/embedding.py:152
  - packages/core/src/contextunity/core/sdk/clients/brain/embedding.py:42
  - services/worker/src/contextunity/worker/jobs/embedding_enrichment_runtime.py:168
  - services/worker/src/contextunity/worker/jobs/embedding_enrichment_runtime.py:181
  - services/worker/src/contextunity/worker/jobs/embedding_enrichment_runtime.py:361
  - services/worker/src/contextunity/worker/jobs/embedding_enrichment_runtime.py:438
  - services/worker/src/contextunity/worker/jobs/embedding_enrichment.py:71
  - services/worker/src/contextunity/worker/jobs/embedding_enrichment.py:112
  - services/worker/src/contextunity/worker/cli.py:141
summary: "With Worker enrichment on and Brain embeddings off, the SDK collapses skipped and claimed-empty to []. Local CLI and Temporal report completed, claimed=0 instead of skipped. W-001 registry and B-002 lease fixes do not cover response projection."
remediation: "Preserve and validate claim status plus jobs before Worker creates its summary; distinguish disabled, empty and malformed."
lint_guard:
  kind: not_lintable
  detail: "An ast_grep ban on `return get_dict_list(result, ...)` in Brain SDK clients would false-positive on legitimately non-status-bearing list RPCs (e.g. get_cells); enforce via a Brain-disabled Worker enrichment contract test."
```

### finding: untyped-payload-dict-get-and-dual-wire-casing

<!-- provenance: Fable:A2-036 | Carbon:AUD-002-050 -->

```yaml
finding_id: U2-080
category: contracts
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/src/contextunity/brain/service/handlers/cell_write.py
  - services/forge/src/contextunity/forge/data/brain_admin_client.py
  - services/shield/src/contextunity/shield/service/handlers/pki_session.py
  - services/router/src/contextunity/router/core/flow_manager.py
  - services/worker/src/contextunity/worker/service.py
  - services/worker/src/contextunity/worker/workflow_rpcs.py
  - services/brain/src/contextunity/brain/service/handlers/synapses.py
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/worker.py
  - services/router/src/contextunity/router/service/registration_projection.py
  - services/router/src/contextunity/router/service/shield_client.py
locations:
  - services/brain/src/contextunity/brain/service/handlers/cell_write.py:190
  - services/brain/src/contextunity/brain/service/handlers/cell_write.py:254
  - services/brain/src/contextunity/brain/service/handlers/cell_write.py:296
  - services/forge/src/contextunity/forge/data/brain_admin_client.py:125
  - services/shield/src/contextunity/shield/service/handlers/pki_session.py:85
  - services/shield/src/contextunity/shield/service/handlers/pki_session.py:109
  - services/router/src/contextunity/router/core/flow_manager.py:119
  - services/worker/src/contextunity/worker/service.py:255
  - services/worker/src/contextunity/worker/workflow_rpcs.py:83
  - services/brain/src/contextunity/brain/service/handlers/synapses.py:159
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/worker.py:96
  - services/router/src/contextunity/router/service/registration_projection.py:140
  - services/router/src/contextunity/router/service/shield_client.py:147
summary: "Service RPC handlers and platform tool callers outside core/sdk parse wire payloads via ad-hoc unit.payload.get(...) / payload.get(...) / result.get(...)—including Shield pki_session.py accepting dual camelCase/snake_case keys (requiredServices/required_services, requestedToken/requested_token)—skipping StrictPayloadModel unknown-field rejection. Additional detail (A2-036): cell_write.py reads storage results through 25 result.get(...) calls (UpsertCell, QueryCells and the single-cell projection). When a storage backend omits or renames a key, UpsertCell returns a successful response with id, tenant_id or content_hash set to null; nothing fails at the handler boundary. The existing result.get rule enforces narrowing for Core SDK and authz only. Forge brain_admin_client.py reads RPC results the same way."
remediation: "Validate service RPC wire payloads through frozen StrictPayloadModel contracts (extra='forbid', single canonical wire field naming) and read ContextUnit.payload through contextunity.core.sdk.payload typed getters. Return a typed row model from the storage port and fail at the handler boundary when a required key is absent."
lint_guard:
  kind: rule
  rules:
    - ARCH-BRAIN-HANDLERS-NO-RAW-RESULT-GET
    - AUDIT-CONTRACTS-NO-RAW-UNIT-PAYLOAD-GET
  detail: "Warn ratchet on result.get(...) under services/brain/.../service/handlers/; 25 live hits, all in cell_write.py. AUDIT-CONTRACTS-NO-RAW-UNIT-PAYLOAD-GET flags direct $UNIT.payload.get(...) calls across all production packages and services (covering 3 of the 10 sites: router/core/flow_manager.py:119, worker/service.py:255, worker/workflow_rpcs.py:83); local dict payload.get / result.get sites and dual camelCase/snake_case wire keys in pki_session.py require frozen StrictPayloadModel contract tests."
```

### finding: brain-trace-truncation-and-formatter-config-bypass

<!-- provenance: Fable:A2-040 | Carbon:AUD-002-047 | Astra:trace-session-false-total -->

```yaml
finding_id: U2-081
category: performance
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py
  - services/brain/src/contextunity/brain/service/handlers/admin.py
  - services/brain/src/contextunity/brain/storage/sqlite/admin_trace_ops.py
  - services/forge/src/contextunity/forge/cli/traces.py
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/formatter.py
  - packages/cli/src/contextunity/cli/commands/forge.py
  - packages/core/src/contextunity/core/sdk/clients/brain/admin.py
locations:
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:117
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:184
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:243
  - services/brain/src/contextunity/brain/service/handlers/admin.py:112
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:245
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:270
  - services/brain/src/contextunity/brain/storage/sqlite/admin_trace_ops.py:217
  - services/brain/src/contextunity/brain/storage/sqlite/admin_trace_ops.py:253
  - services/forge/src/contextunity/forge/cli/traces.py:34
  - services/forge/src/contextunity/forge/cli/traces.py:80
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/formatter.py:24
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/formatter.py:69
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/formatter.py:88
  - packages/core/src/contextunity/core/sdk/clients/brain/admin.py:154
  - packages/core/src/contextunity/core/sdk/clients/brain/admin.py:159
  - services/brain/src/contextunity/brain/service/handlers/admin.py:235
  - services/brain/src/contextunity/brain/service/handlers/admin.py:248
  - services/brain/src/contextunity/brain/storage/sqlite/admin_trace_ops.py:252
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:269
  - packages/cli/src/contextunity/cli/commands/forge.py:105
  - services/forge/src/contextunity/forge/cli/traces.py:29
  - services/forge/src/contextunity/forge/cli/traces.py:62
  - services/forge/src/contextunity/forge/cli/traces.py:77
summary: "Brain get_filter_options and get_session_traces hardcode LIMIT 100 / LIMIT 200 without truncation indicators (while Forge CLI reports len(traces) as 'total' and leaves --hours/--limit unbounded), and Router formatter.py defines FormatterConfig(ge=1, le=1000) without calling model_validate, accepting bool/negative max_table_rows and emitting unescaped Markdown table pipes/newlines. Additional detail (A2-040): list_tenants aggregates every execution_traces row with no tenant filter on each call; the ListTenants handler filters rows by token in Python afterwards (handlers/admin.py:112-115), so a tenant-scoped admin:read token still triggers the full aggregate. get_filter_options runs a DISTINCT ... LIMIT 100 query per column with no truncation flag, so a deployment with more than 100 tenants, users or graphs cannot select the rest from the Forge filter. search_traces runs a second COUNT(*) with the same WHERE for every page. Astra verification (trace-session-false-total): Overlaps Carbon AUD-002-047 (which covers get_session_traces LIMIT 200 and forge/cli/traces.py:34,80 alongside get_filter_options LIMIT 100 and Router formatter). Astra additionally caught packages/cli/src/contextunity/cli/commands/forge.py:105-109 (unified CLI also dropping --hours and --limit when --session is given) and the misleading 'Fetch all traces' contracts in core/sdk/clients/brain/admin.py:154 and brain/service/handlers/admin.py:235. Fable A2-040 only covered get_filter_options, not get_session_traces."
remediation: "Surface explicit truncated/has_more metadata and bounded pagination on Brain admin trace/filter endpoints and Forge CLI options, validate formatter node config via FormatterConfig.model_validate, and escape pipe and newline characters in _format_table. Push the tenant filter into list_tenants, return a truncation signal from filter options, and make the total count optional."
lint_guard:
  kind: not_lintable
  detail: "Query-shape issue; guard with a handler test at 101 distinct values asserting a truncation signal, and a storage test asserting list_tenants receives the caller's tenant scope."
```

### finding: stdlib-json-loads-bypasses-core-parsing-and-cli-narrowing

<!-- provenance: Fable:A2-062 | Carbon:AUD-002-043 | Astra:cli-synapse-action-shape-loss -->

```yaml
finding_id: U2-082
category: contracts
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/forge/src/contextunity/forge/store/agents.py
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py
  - packages/cli/src/contextunity/cli/commands/memory.py
  - packages/django/src/contextunity/django/tools/cli.py
  - packages/django/src/contextunity/django/tools/mcp_server.py
  - services/brain/src/contextunity/brain/engrams/provenance.py
  - services/brain/src/contextunity/brain/storage/sqlite/cells.py
  - services/brain/src/contextunity/brain/storage/sqlite/engram_operation_receipts.py
  - services/brain/src/contextunity/brain/storage/sqlite/engram_views.py
  - services/forge/src/contextunity/forge/dashboard/host.py
  - services/forge/src/contextunity/forge/dashboard/pages/specs.py
  - services/router/src/contextunity/router/modules/models/classifier/jev.py
  - services/router/src/contextunity/router/modules/models/classifier/openai.py
  - services/router/src/contextunity/router/modules/models/classifier/subq.py
  - services/router/src/contextunity/router/modules/models/llm/jevai.py
  - packages/core/src/contextunity/core/sdk/clients/brain/synapses.py
  - services/brain/src/contextunity/brain/payloads/synapses.py
locations:
  - services/forge/src/contextunity/forge/store/agents.py:93
  - services/shield/src/contextunity/shield/secrets/sqlite_store.py:163
  - packages/cli/src/contextunity/cli/commands/memory.py:140
  - packages/django/src/contextunity/django/tools/cli.py:84
  - packages/django/src/contextunity/django/tools/mcp_server.py:55
  - services/brain/src/contextunity/brain/engrams/provenance.py:59
  - services/brain/src/contextunity/brain/storage/sqlite/cells.py:34
  - services/brain/src/contextunity/brain/storage/sqlite/engram_operation_receipts.py:587
  - services/brain/src/contextunity/brain/storage/sqlite/engram_views.py:338
  - services/forge/src/contextunity/forge/dashboard/host.py:23
  - services/forge/src/contextunity/forge/dashboard/pages/specs.py:214
  - services/router/src/contextunity/router/modules/models/classifier/jev.py:182
  - services/router/src/contextunity/router/modules/models/classifier/openai.py:198
  - services/router/src/contextunity/router/modules/models/classifier/subq.py:254
  - services/router/src/contextunity/router/modules/models/llm/jevai.py:162
  - packages/cli/src/contextunity/cli/commands/memory.py:132
  - packages/cli/src/contextunity/cli/commands/memory.py:143
  - packages/cli/src/contextunity/cli/commands/memory.py:153
  - packages/core/src/contextunity/core/sdk/clients/brain/synapses.py:188
  - packages/core/src/contextunity/core/sdk/clients/brain/synapses.py:213
  - services/brain/src/contextunity/brain/payloads/synapses.py:138
summary: "19 production call sites across CLI, Django, Brain, Forge, Router, and Shield call bare stdlib json.loads(...) (returning typing.Any) instead of single-owner contextunity.core.parsing.json_loads (returning WireValue), and packages/cli/src/contextunity/cli/commands/memory.py:140 omits JSONDecodeError handling and is_json_dict narrowing (which enforces finite L2 NaN/Infinity rejection per type-boundaries.md) on --action-data. Astra verification (cli-synapse-action-shape-loss): Overlaps Fable A2-062 and Carbon AUD-002-043 (both cite cli/commands/memory.py:140 raw json.loads without decode handling or is_json_dict narrowing). Astra uniquely traced the downstream silent coercion at packages/core/src/contextunity/core/sdk/clients/brain/synapses.py:188 (`action_data or {}`), proving falsy non-dict JSON values (false, 0, []) are silently turned into {} rather than even failing at Brain's Pydantic boundary."
remediation: "Route single-argument JSON decoding across CLI, Django, and services through contextunity.core.parsing.json_loads, narrow L2 JSON payloads via is_json_value / is_json_dict where finite JSON values are required, and handle JSONDecodeError/ValueError cleanly on CLI --action-data."
lint_guard:
  kind: rule
  rules:
    - AUDIT-PARSING-JSON-LOADS-SINGLE-OWNER
  detail: "AUDIT-PARSING-JSON-LOADS-SINGLE-OWNER flags single-argument stdlib json.loads(...) calls across CLI, Django, and all 5 services (19 live hits, leaving multi-argument decoder-hook validators untouched)."
```

### finding: forge-agent-detail-unfiltered-trace-lookup-truncation

<!-- provenance: Carbon:AUD-002-006 -->

```yaml
finding_id: U2-083
category: correctness
severity: medium
status: active
discovered_at: "2026-12-31"
owner_spec: F-001
owner_task: remove-phantom-admin-proto-and-local-agent-store
affected_paths:
  - services/forge/src/contextunity/forge/dashboard/pages/agent_pages.py
locations:
  - services/forge/src/contextunity/forge/dashboard/pages/agent_pages.py:72
  - services/forge/src/contextunity/forge/dashboard/pages/agent_pages.py:74
summary: "agent_detail_context calls brain_client.admin_search_traces(tenant_id=..., limit=200) without agent_id=agent.agent_id and filters in Python, silently showing zero executions once other agents emit 200 newer traces."
remediation: "Pass agent_id=agent.agent_id directly to Brain Execution Trace queries when migrating Forge /agents/ pages off local AgentStore."
lint_guard:
  kind: not_lintable
  detail: "RPC filter forwarding on Forge /agents/{id}/ views is guarded by services/forge/tests/test_admin_decommission.py."
```

### finding: stdlib-exception-subclasses-at-domain-boundaries

<!-- provenance: Carbon:AUD-002-041 -->

```yaml
finding_id: U2-084
category: contracts
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/search_cells.py
  - packages/core/src/contextunity/core/_cell_edge_codec.py
  - packages/core/src/contextunity/core/discovery/async_client.py
  - packages/django/src/contextunity/django/client.py
  - services/brain/src/contextunity/brain/search_cells_contracts.py
  - services/router/src/contextunity/router/cortex/task_dag.py
  - services/router/src/contextunity/router/modules/observability/tool_effects.py
  - services/router/src/contextunity/router/service/stream_executors.py
  - services/worker/src/contextunity/worker/trace_artifact_archive.py
locations:
  - packages/core/src/contextunity/core/search_cells.py:251
  - packages/core/src/contextunity/core/search_cells.py:277
  - packages/core/src/contextunity/core/_cell_edge_codec.py:36
  - packages/core/src/contextunity/core/discovery/async_client.py:15
  - packages/django/src/contextunity/django/client.py:40
  - services/brain/src/contextunity/brain/search_cells_contracts.py:51
  - services/brain/src/contextunity/brain/search_cells_contracts.py:55
  - services/router/src/contextunity/router/cortex/task_dag.py:28
  - services/router/src/contextunity/router/modules/observability/tool_effects.py:88
  - services/router/src/contextunity/router/service/stream_executors.py:35
  - services/worker/src/contextunity/worker/trace_artifact_archive.py:22
summary: "10 public domain/boundary exception classes outside P-101 scope inherit stdlib Exception, ValueError, RuntimeError, or ConnectionError instead of ContextUnityError (and packages/django/client.py:40 raises bare PermissionError), escaping ContextUnityError handlers and losing structured error-code metadata."
remediation: "Reparent public domain and boundary exceptions onto typed ContextUnityError subclasses with registered error codes, and raise SecurityError instead of builtin PermissionError in packages/django/src/contextunity/django/client.py."
lint_guard:
  kind: rule
  rules:
    - AUDIT-CONTRACTS-NO-STDLIB-EXCEPTION-SUBCLASS
  detail: "AUDIT-CONTRACTS-NO-STDLIB-EXCEPTION-SUBCLASS (visibility: [public]) flags public classes inheriting stdlib Exception/ValueError/RuntimeError/ConnectionError outside core/exceptions.py while ignoring module-private _-prefixed control-flow sentinels."
```

### finding: cli-feature-gate-gaps-and-broken-readme-examples

<!-- provenance: Carbon:AUD-002-048 -->

```yaml
finding_id: U2-085
category: ux_parity
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/cli/src/contextunity/cli/commands/cell_edges.py
  - packages/cli/src/contextunity/cli/commands/engrams.py
  - packages/cli/src/contextunity/cli/commands/memory.py
  - packages/cli/src/contextunity/cli/feature_gates.py
  - services/brain/src/contextunity/brain/engrams/curator.py
  - services/brain/src/contextunity/brain/service/handlers/outcomes.py
  - packages/cli/README.md
  - packages/core/README.md
locations:
  - packages/cli/src/contextunity/cli/commands/cell_edges.py:16
  - packages/cli/src/contextunity/cli/commands/cell_edges.py:27
  - packages/cli/src/contextunity/cli/commands/cell_edges.py:69
  - packages/cli/src/contextunity/cli/commands/engrams.py:28
  - packages/cli/src/contextunity/cli/commands/memory.py:32
  - packages/cli/src/contextunity/cli/feature_gates.py:17
  - services/brain/src/contextunity/brain/engrams/curator.py:174
  - services/brain/src/contextunity/brain/service/handlers/outcomes.py:34
  - packages/cli/README.md:158
  - packages/core/README.md:161
  - packages/core/README.md:176
summary: "CLI cell_edges_app, engrams_app, and outcomes_app omit FeatureGateGroup (and cell_edges.py has an identical dead if as_json branch plus unguarded ValidationError), Brain disabled engrams/outcomes gates raise BrainValidationError (INVALID_ARGUMENT) instead of FAILED_PRECONDITION feature-gate codes, packages/cli/README.md instructs --extra local-vectors (nonexistent), and packages/core/README.md references nonexistent self.ctx.tenant_id (actual: caller_tenant) and stale file paths."
remediation: "Raise dedicated FAILED_PRECONDITION feature-gate error codes for disabled Brain engrams and outcomes, wire cell_edges_app/engrams_app/outcomes_app into FeatureGateGroup + BRAIN_FEATURE_GATES, render distinct human vs --json output in cell_edges.py, and reconcile packages/cli/README.md and packages/core/README.md against live extras and symbols."
lint_guard:
  kind: not_lintable
  detail: "Disabled feature-gate exit-code-1 remedies and README command/snippet parity are guarded by CLI integration_inproc tests and doc review."
```

### finding: security-policies-config-fields-have-no-consumer

<!-- provenance: Fable:A2-033 -->

```yaml
finding_id: U2-086
category: domain_honesty
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/router/src/contextunity/router/core/config/security.py
  - services/brain/src/contextunity/brain/core/config/security.py
locations:
  - services/router/src/contextunity/router/core/config/security.py:10
  - services/router/src/contextunity/router/core/config/security.py:22
  - services/router/src/contextunity/router/core/config/security.py:44
  - services/brain/src/contextunity/brain/core/config/security.py:10
  - services/brain/src/contextunity/brain/core/config/security.py:32
summary: "SecurityPoliciesConfig in Router and Brain declares read_permission, write_permission and default_permissions ('permissions granted to new tokens'), but no production code reads .policies or .default_permissions (0 matches outside the two class definitions and a re-export). An operator who sets security.policies.* changes nothing, and extra='ignore' on the Router model drops misspelled keys silently."
remediation: "Remove the unused models and fields, or wire them to the token and authorization paths they describe."
lint_guard:
  kind: not_lintable
  detail: "Liveness of configuration attribute reads is not reported by dead_tails or expressible as an AST pattern; guard with a config contract test that fails when a declared security field has no reader."
```

### finding: brain-postgres-per-row-insert-loops-in-write-transactions

<!-- provenance: Fable:A2-034 -->

```yaml
finding_id: U2-087
category: performance
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_ingest.py
  - services/brain/src/contextunity/brain/storage/postgres/store/graph_enrichment.py
  - services/brain/src/contextunity/brain/storage/postgres/store/_cell_edges_create.py
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_dependencies.py
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_views.py
locations:
  - services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_ingest.py:306
  - services/brain/src/contextunity/brain/storage/postgres/store/graph_enrichment.py:506
  - services/brain/src/contextunity/brain/storage/postgres/store/_cell_edges_create.py:232
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_dependencies.py:45
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_dependencies.py:96
  - services/brain/src/contextunity/brain/storage/postgres/store/engram_views.py:260
summary: "Six write paths await one single-row INSERT per loop iteration inside an open transaction. The source-revision loop is bounded only by CELL_SOURCE_MAX_RECORDS = 10000, so one ingest issues up to 10000 sequential round trips; latency and lock hold time grow linearly with record count. B-002 scopes other storage modules, not these loops."
remediation: "Batch with executemany or a multi-row INSERT ... SELECT FROM unnest(...)."
lint_guard:
  kind: planned_rule
  detail: "perf.no_io_in_loop reports only open and subprocess sinks today (no database hit); adding awaited execute sinks covers this class after lint-settings calibration."
```

### finding: manifest-admits-parallel-node-mode-that-the-compiler-rejects

<!-- provenance: Fable:A2-035 -->

```yaml
finding_id: U2-088
category: contracts
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/manifest/router.py
  - services/router/src/contextunity/router/cortex/compiler/node_executors/llm_factory.py
locations:
  - packages/core/src/contextunity/core/manifest/router.py:87
  - services/router/src/contextunity/router/cortex/compiler/node_executors/llm_factory.py:97
  - services/router/src/contextunity/router/cortex/compiler/node_executors/llm_factory.py:98
summary: "RouterNodeMode is Literal['default', 'sql_visualizer', 'parallel'], so a manifest with mode: parallel passes validation; the node compiler then raises builtin NotImplementedError, which is not a ContextUnityError subclass."
remediation: "Drop 'parallel' from the Literal until the executor exists, or reject it at manifest validation with a typed error."
lint_guard:
  kind: not_lintable
  detail: "Agreement between a schema Literal and a compiler branch; guard with a manifest-validation contract test in packages/core/tests/manifest that every admitted mode compiles."
```

### finding: retrieve-context-drops-evidence-refs-beyond-64-without-signal

<!-- provenance: Fable:A2-037 -->

```yaml
finding_id: U2-089
category: correctness
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/src/contextunity/brain/service/handlers/retrieve_context.py
locations:
  - services/brain/src/contextunity/brain/service/handlers/retrieve_context.py:222
  - services/brain/src/contextunity/brain/service/handlers/retrieve_context.py:234
summary: "refs is the seed cell refs followed by the traversal edge refs; the handler passes refs[:64] to resolve_engrams_by_evidence_refs. When seeds plus traversed edges exceed 64, the tail edge refs are dropped, engrams reachable only through those edges are not resolved, and the response carries no indication that evidence was cut."
remediation: "Resolve in batches of 64, or return an explicit truncation field."
lint_guard:
  kind: not_lintable
  detail: "Value-dependent truncation; guard with a handler test at 65 or more refs asserting either a truncation field or a batched resolve."
```

### finding: shield-secret-backend-selectors-documented-but-unimplemented

<!-- provenance: Fable:A2-038 -->

```yaml
finding_id: U2-090
category: domain_honesty
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/shield/src/contextunity/shield/secrets/factory.py
  - services/shield/src/contextunity/shield/config.py
  - services/shield/src/contextunity/shield/secrets/models.py
  - docs/environment.md
locations:
  - services/shield/src/contextunity/shield/secrets/factory.py:60
  - services/shield/src/contextunity/shield/secrets/factory.py:65
  - services/shield/src/contextunity/shield/secrets/factory.py:69
  - services/shield/src/contextunity/shield/config.py:21
  - services/shield/src/contextunity/shield/secrets/models.py:30
  - docs/environment.md:239
summary: "SHIELD_SECRET_BACKEND=postgres or vault passes config validation and stops Shield with builtin NotImplementedError; the unknown-backend error text names both as supported and docs/environment.md:239-240 documents them with SHIELD_SECRET_DSN. SecretStoreConfig (models.py:30) is referenced only by a re-export and its backend_type default 'env' disagrees with the live SQLITE default. S-001 owns the Postgres store; vault is backlog."
remediation: "When the Postgres store lands, raise a typed ConfigurationError for selectors that remain unimplemented, correct the error text and the environment row, and delete SecretStoreConfig. (Candidate owner spec(s) S-001 do not cover all affected_paths; keep planned until scope is aligned or split.)"
lint_guard:
  kind: rule
  rules:
    - syntax.reachable_stub
  detail: "Built-in rule reports create_secret_backend (factory.py:15) as a reachable NotImplementedError stub."
```

### finding: web-search-tool-returns-placeholder-text-as-search-results

<!-- provenance: Fable:A2-042 -->

```yaml
finding_id: U2-091
category: domain_honesty
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/web_search.py
locations:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/web_search.py:40
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/web_search.py:171
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/web_search.py:173
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/web_search.py:175
summary: "WebSearchConfig (frozen, extra='forbid') accepts provider 'serper' and 'duckduckgo', and the executor returns the literal sentences 'SERPER stub search results ... NotImplemented' and 'DDG stub search results ... NotImplemented' as web_search_results. The node reports success and the downstream synthesis prompt receives the placeholder as retrieved web evidence. A Google failure appends f'Search Error: {e}' to the same result list, so exception text enters the prompt the same way."
remediation: "Drop the two unimplemented literals or raise a typed error for them; return provider failures as a typed tool error, not as result text."
lint_guard:
  kind: not_lintable
  detail: "Stub is a returned string, not a raise, so syntax.reachable_stub does not see it; guard with a table test over every Literal provider asserting a typed error or real results."
```

### finding: django-mcp-invalid-request-id

<!-- provenance: Astra:django-mcp-invalid-request-id -->

```yaml
finding_id: U2-092
category: contracts
severity: low
status: completed
discovered_at: "2026-12-31"
verified_in: "P-310 (django-mcp-auth-and-jsonrpc-hardening): bool, object and array JSON-RPC ids are rejected before dispatch with -32600 and id null, and non-finite numbers on the wire are rejected while decoding with -32700 and id null; test_jsonrpc_request_id_matrix verifies both on HTTP, ASGI and stdio."
owner_spec: P-310
owner_task: django-mcp-auth-and-jsonrpc-hardening
affected_paths:
  - packages/django/src/contextunity/django/tools/mcp_server.py
locations:
  - packages/django/src/contextunity/django/tools/mcp_server.py:45
  - packages/django/src/contextunity/django/tools/mcp_server.py:180
  - packages/django/src/contextunity/django/tools/mcp_server.py:228
summary: "An object-valued id on a JSON-RPC 2.0 ping returns a success object with that same invalid id. JSON-RPC §4 permits String, Number or Null, not objects or booleans."
remediation: "Check the request identifier before dispatch; return Invalid Request with null id for invalid types and preserve absent-id notifications."
lint_guard:
  kind: not_lintable
  detail: "JSON-RPC 2.0 id type validation (absent notification vs null vs str/int/float vs invalid bool/dict/list) requires table-driven protocol unit tests."
```

### finding: trace-timing-statistics-parity

<!-- provenance: Astra:trace-timing-statistics-parity -->

```yaml
finding_id: U2-093
category: correctness
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py
  - services/forge/src/contextunity/forge/dashboard/pages/specs.py
locations:
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:144
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:472
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:479
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py:105
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:142
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:145
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py:164
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py:542
  - services/forge/src/contextunity/forge/dashboard/pages/specs.py:183
  - services/forge/src/contextunity/forge/dashboard/pages/specs.py:238
summary: "For timings 100 and 200 ms SQLite selects 200 as p95, PostgreSQL interpolates 195. For 100 and 101 ms SQLite truncates the mean to 100 and PostgreSQL numeric-to-int rounds to 101."
remediation: "Specify a shared percentile and rounding rule; compare both implementations on identical durations."
lint_guard:
  kind: not_lintable
  detail: "Cross-backend percentile interpolation and integer rounding semantics require paired SQLite/PostgreSQL storage parity fixtures."
```

### finding: router-exports-stub-connectors-that-raise-on-first-use

<!-- provenance: Fable:A2-063 -->

```yaml
finding_id: U2-094
category: domain_honesty
severity: low
status: active
discovered_at: "2026-12-31"
owner_spec: R-104
owner_task: router-dead-code-layering-and-perf
affected_paths:
  - services/router/src/contextunity/router/modules/connectors/api.py
  - services/router/src/contextunity/router/modules/connectors/rss.py
  - services/router/src/contextunity/router/modules/connectors/web.py
  - services/router/src/contextunity/router/modules/connectors/__init__.py
locations:
  - services/router/src/contextunity/router/modules/connectors/api.py:18
  - services/router/src/contextunity/router/modules/connectors/rss.py:18
  - services/router/src/contextunity/router/modules/connectors/web.py:282
  - services/router/src/contextunity/router/modules/connectors/__init__.py:11
  - services/router/src/contextunity/router/modules/connectors/api.py:13
summary: "APIConnector, RSSConnector and WebScraperConnector are exported in __all__, never instantiated in production source, and raise NotImplementedError on first iteration; the helper _async_iterator_marker is copied into three files. A plugin that uses them fails at run time, not at import or registration. R-104 R18 names the api and web stubs; rss.py belongs to the same cleanup."
remediation: "Delete the three stub connectors, the copied helper and their exports."
lint_guard:
  kind: planned_rule
  detail: "syntax.reachable_stub reports 3 stubs workspace-wide and misses these async-generator stubs, and dead_tails is silent because of the __init__ re-export; calibrate the stub rule for async generators."
```

### finding: cli-client-service-accessors-raise-not-implemented

<!-- provenance: Fable:A2-064 -->

```yaml
finding_id: U2-095
category: domain_honesty
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/cli/src/contextunity/cli/client.py
locations:
  - packages/cli/src/contextunity/cli/client.py:124
  - packages/cli/src/contextunity/cli/client.py:127
  - packages/cli/src/contextunity/cli/client.py:130
summary: "CLIClient.worker, .shield and .forge are annotated '-> None' and raise NotImplementedError. They advertise service accessors that do not exist; dead_tails reports only CLIClient.shield."
remediation: "Remove the three methods until a client exists."
lint_guard:
  kind: planned_rule
  detail: "dead_tails.unreachable reports 1 of the 3 methods today (client.py:127); the other two need the stub rule calibrated for methods that only raise NotImplementedError."
```

### finding: synapse-read-standard-depth-tier-is-unreachable

<!-- provenance: Fable:A2-065 -->

```yaml
finding_id: U2-096
category: correctness
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/router/src/contextunity/router/cortex/brain_reads/contracts.py
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/read_synapse.py
locations:
  - services/router/src/contextunity/router/cortex/brain_reads/contracts.py:282
  - services/router/src/contextunity/router/cortex/brain_reads/contracts.py:284
  - services/router/src/contextunity/router/cortex/brain_reads/contracts.py:277
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/brain/read_synapse.py:46
summary: "depth_for_limit returns 'shallow' for limit <= 3 before it tests 'limit <= standard', and read_synapse calls it with standard=3, so the standard branch can never be taken: synapse reads are only shallow, deep or research. The degradation caps (shallow 1, standard 3, deep 10) then apply non-monotonically in the requested limit: limit 3 is labelled shallow and limit 4 is labelled deep."
remediation: "Derive the shallow threshold from the caps table, or pass distinct shallow and standard bounds."
lint_guard:
  kind: not_lintable
  detail: "Value-dependent dead branch; guard with a table-driven test over (limit, pressure) in services/router/tests/unit/cortex."
```

### finding: sql-visualizer-truncates-rows-and-json-without-signal

<!-- provenance: Fable:A2-066 -->

```yaml
finding_id: U2-097
category: correctness
severity: low
status: completed
verified_in: "R-103 (451c5c99): sql_visualizer.py bounds table rows and message data before serialization with total_rows/truncated metadata; ARCH-JSON-NO-SERIALIZED-SLICE has 0 hits in the file"
discovered_at: "2026-12-31"
owner_spec: R-103
owner_task: sql-readonly-defense-hardening
affected_paths:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/sql_visualizer.py
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql.py
locations:
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/sql_visualizer.py:236
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/sql_visualizer.py:275
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/sql_visualizer.py:373
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql.py:326
summary: "The AIMessage content and the LLM data context are JSON cut at a character offset (json_dumps(...)[:2000] and [:4000]), so any payload over the limit is syntactically invalid JSON in message history and in the prompt. Table components keep rows[:200] with no total or truncated flag."
remediation: "Bound the rows before serialization and set explicit total and truncated fields."
lint_guard:
  kind: rule
  rules:
    - ARCH-JSON-NO-SERIALIZED-SLICE
  detail: "Warn ratchet on json_dumps(...)[:N] and json.dumps(...)[:N]; 2 live hits. The rows[:200] cut needs the component test named in the remediation task."
```

### finding: conversation-record-tool-writes-constant-status-and-iterations

<!-- provenance: Fable:A2-070 -->

```yaml
finding_id: U2-098
category: domain_honesty
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/router/src/contextunity/router/modules/tools/brain_trace_payloads.py
  - services/router/src/contextunity/router/modules/tools/brain_trace_tools.py
  - services/router/src/contextunity/router/service/mixins/execution/trace_projection.py
locations:
  - services/router/src/contextunity/router/modules/tools/brain_trace_payloads.py:110
  - services/router/src/contextunity/router/modules/tools/brain_trace_payloads.py:111
  - services/router/src/contextunity/router/modules/tools/brain_trace_tools.py:144
  - services/router/src/contextunity/router/service/mixins/execution/trace_projection.py:175
summary: "_conversation_record_metadata writes 'status': 'completed' as a literal and its one caller passes iterations=0, so every conversation record states completed and zero iterations whatever the run did. user_query and final_answer are cut at 2000 characters and extract_answer at 5000 with no truncated marker."
remediation: "Pass the real status and iteration count, or remove the two fields; mark truncation."
lint_guard:
  kind: not_lintable
  detail: "Constant field values; guard with a unit test on the metadata builder in services/router/tests/unit/tools."
```

### finding: cli-readme-command-reference-omits-registered-command-groups

<!-- provenance: Fable:A2-071 -->

```yaml
finding_id: U2-099
category: ux_parity
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/cli/README.md
  - packages/cli/src/contextunity/cli/main.py
locations:
  - packages/cli/README.md:27
  - packages/cli/src/contextunity/cli/main.py:103
  - packages/cli/src/contextunity/cli/main.py:176
  - packages/cli/src/contextunity/cli/main.py:318
  - packages/cli/src/contextunity/cli/main.py:375
  - packages/cli/src/contextunity/cli/main.py:383
summary: "The README 'Command Reference' lists up, status, version, local up, config init/show and memory engrams. main.py also registers local init/start/status/stop, local auth, contracts and the groups auth, forge, debug, fault-spool, router, tenant, agent and brain. An operator reading the package README finds no entry for the credential, tenant, debug or fault-spool commands."
remediation: "Generate the reference table from the contracts command export and check it in the docs gate."
lint_guard:
  kind: not_lintable
  detail: "Documentation parity; guard with a docs check that compares the 'contextunity contracts' command-registry export with the README table."
```

## Architecture, Layering & Packaging Findings

### finding: core-undeclared-httpx-crashes-standalone-health-and-fetch

<!-- provenance: Fable:A2-043 | Carbon:AUD-002-023 | Astra:core-health-undeclared-httpx -->

```yaml
finding_id: U2-100
category: platform
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/service_health/reader.py
  - packages/core/src/contextunity/core/security/fetch.py
  - packages/core/pyproject.toml
  - services/forge/pyproject.toml
  - services/forge/src/contextunity/forge/cli/status.py
locations:
  - packages/core/src/contextunity/core/service_health/reader.py:17
  - packages/core/src/contextunity/core/security/fetch.py:90
  - packages/core/src/contextunity/core/security/fetch.py:149
  - packages/core/pyproject.toml:18
  - services/forge/pyproject.toml:47
  - packages/core/src/contextunity/core/service_health/reader.py:382
  - services/forge/src/contextunity/forge/cli/status.py:17
  - services/forge/pyproject.toml:17
  - services/forge/pyproject.toml:42
summary: "contextunity-core imports httpx at top level in service_health/reader.py and inside security/fetch.py while neither packages/core/pyproject.toml nor services/forge/pyproject.toml declares httpx as a runtime dependency (forge/pyproject.toml:47 only declares the separate dev package 'httpx2>=0.1.0' used by test_forge_auth_login.py:15), crashing standalone contextunity-forge status with ModuleNotFoundError. Additional detail (A2-043): packages/core/pyproject.toml declares grpcio, grpcio-health-checking, protobuf, pydantic, cryptography, PyYAML, typer and rich; httpx is in neither the dependencies nor an extra. service_health/reader.py imports httpx at module level and fetch_safe_url imports it with no ImportError handling. With contextunity-core installed alone, or with contextunity-django (core plus Django), importing the reader or calling fetch_safe_url raises ModuleNotFoundError; the workspace hides this because Router and Brain declare httpx. Astra verification (core-health-undeclared-httpx): Overlaps Fable A2-043 and Carbon AUD-002-023. Astra uniquely cites the exact Forge CLI call site (services/forge/src/contextunity/forge/cli/status.py:17) and line 382 of reader.py; Fable and Carbon additionally caught packages/core/src/contextunity/core/security/fetch.py:90."
remediation: "Replace httpx in Core service_health/reader.py and security/fetch.py with stdlib transport (removing undeclared httpx imports from contextunity-core) and verify isolated standalone wheel import for both contextunity-core and contextunity-forge status. Keep httpx2 in Forge's dev group since test_forge_auth_login.py imports it. (Candidate owner spec(s) P-205 do not cover all affected_paths; keep planned until cross-package Forge verification closes alongside P-311.)"
lint_guard:
  kind: rule
  rules:
    - AUDIT-ARCH-CORE-NO-UNDECLARED-HTTPX
  detail: "AUDIT-ARCH-CORE-NO-UNDECLARED-HTTPX flags undeclared httpx imports across packages/core (service_health/reader.py and security/fetch.py)."
```

### finding: shield-pii-validator-fail-open-and-raw-yaml-load

<!-- provenance: Carbon:AUD-002-022 -->

```yaml
finding_id: U2-101
category: domain_honesty
severity: high
status: completed
discovered_at: "2026-12-31"
verified_in: "S-003 (fb9e74d8): PII rules load through core.parsing and missing, malformed or dependency-less configurations raise ConfigurationError, verified by services/shield/tests/firewall; AUDIT-PARSING-YAML-SAFE-LOAD-SINGLE-OWNER has 0 hits and syntax.swallowed_error has 0 hits in pii.py."
owner_spec: S-003
owner_task: scan-input-bounds-and-severity-policy
affected_paths:
  - services/shield/src/contextunity/shield/firewall/pii.py
locations:
  - services/shield/src/contextunity/shield/firewall/pii.py:80
  - services/shield/src/contextunity/shield/firewall/pii.py:84
  - services/shield/src/contextunity/shield/firewall/pii.py:106
  - services/shield/src/contextunity/shield/firewall/pii.py:188
  - services/shield/src/contextunity/shield/firewall/pii.py:193
summary: "load_pii_rules catches and logs all YAML/file/regex errors and returns an empty or truncated pattern list so PIIValidator.check returns passed=True on uninspected PII, missing presidio-analyzer under strategy='presidio' silently mutates self._strategy = 'pattern', and load_pii_rules calls raw yaml.safe_load instead of contextunity.core.parsing.yaml_load."
remediation: "Load PII rules via contextunity.core.parsing.yaml_load and raise ConfigurationError at startup on missing, unreadable, or malformed PII rule files or when strategy in ('presidio', 'both') lacks presidio-analyzer."
lint_guard:
  kind: rule
  rules:
    - AUDIT-PARSING-YAML-SAFE-LOAD-SINGLE-OWNER
    - syntax.swallowed_error
  detail: "AUDIT-PARSING-YAML-SAFE-LOAD-SINGLE-OWNER and syntax.swallowed_error flag direct yaml.safe_load usage and log-only exception swallowing in pii.py."
```

### finding: router-otlp-profile-unguarded-optional-extra-imports

<!-- provenance: Carbon:AUD-002-024 -->

```yaml
finding_id: U2-102
category: platform
severity: high
status: active
discovered_at: "2026-12-31"
owner_spec: R-104
owner_task: router-outbound-ssrf-fault-spool-and-async-hardening
affected_paths:
  - services/router/src/contextunity/router/modules/observability/otlp_profile.py
  - services/router/src/contextunity/router/modules/observability/external_telemetry_runtime.py
  - services/router/pyproject.toml
locations:
  - services/router/src/contextunity/router/modules/observability/otlp_profile.py:19
  - services/router/src/contextunity/router/modules/observability/otlp_profile.py:27
  - services/router/src/contextunity/router/modules/observability/external_telemetry_runtime.py:41
  - services/router/pyproject.toml:86
summary: "otlp_profile.py unconditionally imports optional [observability] extra dependencies (opentelemetry, requests, urllib3) absent from contextunity-router base dependencies, raising unhandled ModuleNotFoundError during terminal trace export when an exporter profile is configured on a base Router install."
remediation: "Guard optional [observability] imports in otlp_profile.py and validate their availability at Router startup whenever OTLP exporter profiles are enabled, failing closed with ConfigurationError naming contextunity-router[observability]."
lint_guard:
  kind: not_lintable
  detail: "Startup ConfigurationError gating when OTLP exporter profiles are enabled without optional contextunity-router[observability] extras (opentelemetry, requests, urllib3) is behavioral and verified by unit tests in services/router/tests/unit/."
```

### finding: sdk-bootstrap-infinite-worker-retry-stalls-stream

<!-- provenance: Astra:AB02 -->

```yaml
finding_id: U2-103
category: reliability
severity: high
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/sdk/bootstrap/loop.py
  - services/worker/src/contextunity/worker/engines/huey_engine.py
  - services/worker/src/contextunity/worker/jobs/workflow_dispatch.py
locations:
  - packages/core/src/contextunity/core/sdk/bootstrap/loop.py:251
  - packages/core/src/contextunity/core/sdk/bootstrap/loop.py:256
  - packages/core/src/contextunity/core/sdk/bootstrap/loop.py:282
  - packages/core/src/contextunity/core/sdk/bootstrap/loop.py:465
  - packages/core/src/contextunity/core/sdk/bootstrap/loop.py:470
  - packages/core/src/contextunity/core/sdk/bootstrap/loop.py:500
  - services/worker/src/contextunity/worker/engines/huey_engine.py:177
  - services/worker/src/contextunity/worker/jobs/workflow_dispatch.py:107
summary: "After Router registration, a permanently rejected Worker schedule (nonempty Huey batch or unknown workflow) retries forever or until cancellation. Both loops stall before opening the federated tool stream. The 300s cap limits delay, not attempts. W-001 covers Huey cron, not SDK retry semantics."
remediation: "Distinguish retryable transport errors from terminal schedule errors and surface terminal bootstrap failure."
lint_guard:
  kind: not_lintable
  detail: "Distinguishing retryable gRPC transport codes (UNAVAILABLE, DEADLINE_EXCEEDED) from terminal rejections (INVALID_ARGUMENT, FAILED_PRECONDITION, PERMISSION_DENIED) requires contract tests exercising both loops."
```

### finding: oversized-multi-domain-modules-and-extreme-complexity-callables

<!-- provenance: Fable:A2-030 | Carbon:AUD-002-008 -->

```yaml
finding_id: U2-104
category: architecture
severity: medium
status: active
discovered_at: "2026-12-31"
owner_spec: P-304
affected_paths:
  - services/router/src/contextunity/router/modules/models/invocation_gateway.py
  - services/router/src/contextunity/router/cortex/fault_spool_store.py
  - packages/core/src/contextunity/core/manifest/router.py
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py
  - packages/core/src/contextunity/core/manifest/generators.py
  - services/forge/src/contextunity/forge/dashboard/pages/trace_view.py
  - services/router/src/contextunity/router/cortex/compiler/node_executors/llm_request.py
  - services/router/src/contextunity/router/modules/observability/run_evidence.py
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/classify.py
  - packages/core/src/contextunity/core/sdk/streaming/bidi.py
  - services/brain/src/contextunity/brain/storage/sqlite/engram_operation_receipts.py
  - services/brain/src/contextunity/brain/service/nlp.py
  - packages/cli/src/contextunity/cli/introspection_client.py
locations:
  - services/router/src/contextunity/router/modules/models/invocation_gateway.py:1573
  - services/router/src/contextunity/router/cortex/fault_spool_store.py:1215
  - packages/core/src/contextunity/core/manifest/router.py:956
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py:378
  - packages/core/src/contextunity/core/manifest/generators.py:86
  - services/forge/src/contextunity/forge/dashboard/pages/trace_view.py:44
  - services/router/src/contextunity/router/cortex/compiler/node_executors/llm_request.py:19
  - services/router/src/contextunity/router/cortex/fault_spool_store.py:1
  - packages/core/src/contextunity/core/manifest/router.py:1
  - services/router/src/contextunity/router/modules/observability/run_evidence.py:1
  - services/router/src/contextunity/router/cortex/compiler/platform_tools/classify.py:1
  - packages/core/src/contextunity/core/sdk/streaming/bidi.py:1
  - services/brain/src/contextunity/brain/storage/sqlite/engram_operation_receipts.py:1
  - services/brain/src/contextunity/brain/service/nlp.py:1
  - packages/cli/src/contextunity/cli/introspection_client.py:80
summary: "Outside invocation_gateway.py (1,573 prod LOC, owned separately by R-103/R-104), monolithic multi-domain modules up to 1,215 prod LOC (fault_spool_store.py, exceeding max_file_prod_lines_error: 1000 while reported at configured warn ratchet severity) and callables with cognitive complexity up to 153 (resolve_toolkits cx=153, generate_router_registration_bundle cx=135, parse_introspection_project cx=71) concentrate unrelated responsibilities. Additional detail (A2-030): acdd lint reports 25 production files above the 600-line limit (syntax.file_prod_lines_exceeded; 3 above the 1000-line error ceiling, 22 between 607 and 956) and 185 callables above cognitive complexity 20 (syntax.cognitive_complexity_exceeded; 184 under packages/ and services/, 1 in scripts/). This finding cites the hotspots of both lists. Files: the three non-migration files at 950 production lines or more (invocation_gateway.py 1573, fault_spool_store.py 1215, manifest/router.py 956); the migration 0001_brain_v1_canonical.py (2052) is excluded. Callables: the four at complexity 99 or more outside scripts/ and ExecuteTool: resolve_toolkits 153 (bootstrap/api.py:378), generate_router_registration_bundle 135 (generators.py:86), build_trace_detail_context 121 (trace_view.py:44) and prepare_model_request 99 (llm_request.py:19). ExecuteTool (214, tool.py:77) is excluded because R-104 R14 owns its split. R-103 task invocation-gateway-transport-decomposition (AC-1) owns the first split of invocation_gateway.py from 1573 to below 900 production lines. No domain spec plans a split of the other six; P-309 lists manifest/router.py and bootstrap/api.py in owners for the prompt-ref fix only."
remediation: "Decompose >600 prod-LOC modules along cohesive domain seams and flatten >20 cognitive-complexity callables into typed domain phases. R-103 invocation-gateway-transport-decomposition performs the first split of invocation_gateway.py. P-304 owns the reduction of that file to the 600-line limit if it is still above it after R-103, the other two files, the four callables, and the remaining entries of both lint lists. Split along domain seams, never into helpers or utils modules."
lint_guard:
  kind: rule
  rules:
    - syntax.file_prod_lines_exceeded
    - syntax.cognitive_complexity_exceeded
  detail: "Built-in warn ratchets report every cited file and callable (workspace totals at 4c779185: 25 files, 185 callables); the Git baseline ratchet already blocks growth above the error ceiling. syntax.file_prod_lines_exceeded (configured at severity: warn with max_file_prod_lines: 600 and max_file_prod_lines_error: 1000) and syntax.cognitive_complexity_exceeded (ceiling 20) ratchet module size and callable complexity under P-304."
```

### finding: dead-shadow-modules-duplicate-schemas-and-extension-leaks

<!-- provenance: Fable:A2-026 | Carbon:AUD-002-049 | Astra:AB14 -->

```yaml
finding_id: U2-105
category: hygiene
severity: medium
status: active
discovered_at: "2026-12-31"
owner_spec: P-304
owner_task: services-cycles-and-dead-tails-remediation
affected_paths:
  - services/router/src/contextunity/router/modules/models/llm/_openai_compat.py
  - services/router/src/contextunity/router/modules/models/llm/openai_compat.py
  - services/router/src/contextunity/router/modules/models/llm/rlm.py
  - services/router/src/contextunity/router/modules/models/provider_usage.py
  - services/router/src/contextunity/router/cortex/tenant_resolution.py
  - services/brain/src/contextunity/brain/modules/intelligence/hub.py
  - packages/core/src/contextunity/core/pricing.py
  - packages/core/src/contextunity/core/grpc_error_classification.py
  - services/router/src/contextunity/router/modules/models/llm/openai.py
locations:
  - services/router/src/contextunity/router/modules/models/llm/_openai_compat.py:17
  - services/router/src/contextunity/router/modules/models/llm/_openai_compat.py:77
  - services/router/src/contextunity/router/modules/models/llm/_openai_compat.py:146
  - services/router/src/contextunity/router/modules/models/llm/openai_compat.py:168
  - services/router/src/contextunity/router/modules/models/llm/_openai_compat.py:1
  - services/router/src/contextunity/router/modules/models/llm/openai_compat.py:99
  - services/router/src/contextunity/router/modules/models/llm/rlm.py:272
  - services/router/src/contextunity/router/modules/models/provider_usage.py:16
  - services/router/src/contextunity/router/cortex/tenant_resolution.py:9
  - services/brain/src/contextunity/brain/modules/intelligence/hub.py:1
  - packages/core/src/contextunity/core/pricing.py:28
  - packages/core/src/contextunity/core/grpc_error_classification.py:65
  - services/router/src/contextunity/router/modules/models/llm/openai_compat.py:19
  - services/router/src/contextunity/router/modules/models/llm/openai.py:48
  - services/router/src/contextunity/router/modules/models/llm/openai.py:207
summary: "Dead shadow clones (_openai_compat.py, openai_compat.py:build_openai_messages, brain/modules/intelligence/ IntelligenceHub), verbatim duplicate _PROVIDER_SCHEMAS / provider_usage_schema across core/pricing.py and router/modules/models/provider_usage.py, pass-through router/cortex/tenant_resolution.py, and hardcoded COMMERCE/WORKSHOP prefixes and product/taxonomy prompts in Core and Router violate single-owner and extension-neutrality rules. Astra verification (AB14): Covered by both Fable A2-026 (owner=P-304, dedicated finding) and Carbon AUD-002-049 (owner=None, bundled with other dead shadow clones and extension leaks). AB14 assigns owner_spec=R-104 (router-dead-code-layering-and-perf, whose scope includes services/router/src/contextunity/router/) and adds openai.py:48,207 as live consumer evidence."
remediation: "Delete verified dead shadow modules (_openai_compat.py, brain/modules/intelligence/, dead RLM commerce methods), consolidate provider_usage_schema onto one Core owner and inline tenant_resolution.py, and remove COMMERCE/WORKSHOP prefixes from Core _SERVICE_PREFIX_MAP."
lint_guard:
  kind: rule
  rules:
    - dead_tails.unreachable
    - duplicates.exact
    - duplicates.signature_homonym
  detail: "Built-in rules duplicates.exact, duplicates.signature_homonym, and dead_tails.unreachable flag dead shadow clones (_openai_compat.py, IntelligenceHub) and duplicate provider schemas."
```

### finding: core-eager-init-import-scc-and-upward-project-sdk-coupling

<!-- provenance: Carbon:AUD-002-005 -->

```yaml
finding_id: U2-106
category: architecture
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/__init__.py
  - packages/core/src/contextunity/core/tokens.py
  - packages/core/src/contextunity/core/signing/registry.py
  - packages/core/src/contextunity/core/cli/validate.py
locations:
  - packages/core/src/contextunity/core/__init__.py:106
  - packages/core/src/contextunity/core/tokens.py:530
  - packages/core/src/contextunity/core/signing/registry.py:73
  - packages/core/src/contextunity/core/cli/validate.py:10
summary: "packages/core/__init__.py forms a 70-module eager import SCC across generated *_pb2_grpc stubs and core/sdk, while Core kernel modules (tokens.py, signing/registry.py, cli/validate.py) import project-facing SDK runtime modules slated for packages/sdk extraction."
remediation: "Make core/__init__.py lazy and sever upward Core-kernel imports into project-SDK runtime modules (core/sdk/{identity,bootstrap,streaming,clients,client,toolkit}) before extracting packages/sdk. (Candidate owner spec(s) P-205 do not cover all affected_paths; keep planned until scope is aligned or split.)"
lint_guard:
  kind: rule
  rules:
    - AUDIT-ARCH-CORE-KERNEL-NO-PROJECT-SDK
    - cycles.scc
  detail: "AUDIT-ARCH-CORE-KERNEL-NO-PROJECT-SDK and cycles.scc detect Core-kernel imports into project-SDK runtime modules and intra-package import SCCs."
```

### finding: intra-service-upward-layer-dependencies

<!-- provenance: Carbon:AUD-002-007 | Astra:AB13 -->

```yaml
finding_id: U2-107
category: architecture
severity: medium
status: active
discovered_at: "2026-12-31"
owner_spec: P-304
owner_task: services-cycles-and-dead-tails-remediation
affected_paths:
  - services/brain/src/contextunity/brain/core/config/main.py
  - services/brain/src/contextunity/brain/search_cells.py
  - services/brain/src/contextunity/brain/modules/intelligence/hub.py
  - services/router/src/contextunity/router/core/config/main.py
  - services/router/src/contextunity/router/core/config/derived_runtime.py
  - services/router/src/contextunity/router/core/plugins.py
  - services/router/src/contextunity/router/core/registry.py
  - services/worker/src/contextunity/worker/core/brain_token.py
  - services/forge/src/contextunity/forge/auth/login.py
  - services/router/src/contextunity/router/modules/models/runtime_gateway.py
  - services/router/src/contextunity/router/modules/observability/runtime_run_recorder.py
  - services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_setup.py
  - services/worker/src/contextunity/worker/config.py
locations:
  - services/brain/src/contextunity/brain/core/config/main.py:384
  - services/brain/src/contextunity/brain/search_cells.py:24
  - services/brain/src/contextunity/brain/modules/intelligence/hub.py:9
  - services/router/src/contextunity/router/core/config/main.py:121
  - services/router/src/contextunity/router/core/config/derived_runtime.py:45
  - services/router/src/contextunity/router/core/plugins.py:22
  - services/router/src/contextunity/router/core/registry.py:21
  - services/worker/src/contextunity/worker/core/brain_token.py:61
  - services/forge/src/contextunity/forge/auth/login.py:19
  - services/router/src/contextunity/router/modules/models/runtime_gateway.py:6
  - services/router/src/contextunity/router/modules/models/runtime_gateway.py:65
  - services/router/src/contextunity/router/modules/observability/runtime_run_recorder.py:84
  - services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_setup.py:33
  - services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_setup.py:41
  - services/worker/src/contextunity/worker/config.py:17
summary: "Lower config/domain/auth modules import upward at runtime into gRPC service, model, cortex, or dashboard layers across Brain (core/search_cells/modules -> service), Router (core/config -> modules/cortex/service violating router-architecture.md pure core/config, plus undocumented runtime core/plugins and core/registry -> cortex/types; TYPE_CHECKING-only annotations in core/interfaces.py are excluded), Worker (core/brain_token -> config), and Forge (auth -> dashboard). Astra verification (AB13): Partial overlap with Carbon AUD-002-007 (intra-service-upward-layer-dependencies, owner=P-304), which on the Router side covers only router/core/config -> modules/cortex/service (derived_runtime.py -> shield_check.py) and core/{plugins,registry} -> cortex/types. AB13 uncovers the much larger modules/ and cortex/ -> service/mixins/execution/runtime_evidence_setup.py inversion (11 of 19 files) and the runtime_evidence_setup <-> runtime_run_recorder cycle tracked by R-104 R14. Fable has no matching finding Note on Worker cycle direction: worker/config.py:17 imports worker/core/tenant_gate.py while worker/core/brain_token.py:61 (and sibling core modules) import worker/config.py, creating a bidirectional worker/config <-> worker/core import cycle."
remediation: "Invert runtime upward dependencies via leaf contracts or composition-time injection across Brain domain, Router core/config and core runtime registries, Worker core, and Forge auth, and codify the runtime-only router/core -> cortex/modules boundary (allowing TYPE_CHECKING annotations) in router-architecture.md under P-304 Single canonical audit owner: P-304 (services-cycles-and-dead-tails-remediation); coordinate the Router lower->service subset with R-104 (router-dead-code-layering-and-perf) so files are refactored once."
lint_guard:
  kind: rule
  rules:
    - AUDIT-ARCH-BRAIN-DOMAIN-NO-SERVICE
    - AUDIT-ARCH-ROUTER-CONFIG-NO-UPPER-LAYERS
    - AUDIT-ARCH-FORGE-AUTH-NO-DASHBOARD
    - AUDIT-ARCH-ROUTER-CORE-NO-CORTEX
    - AUDIT-ARCH-ROUTER-LOWER-NO-SERVICE
    - AUDIT-ARCH-WORKER-CONFIG-NO-CORE
  detail: "AUDIT-ARCH-BRAIN-DOMAIN-NO-SERVICE, AUDIT-ARCH-ROUTER-CONFIG-NO-UPPER-LAYERS (scoped to router/core/config/** so TYPE_CHECKING annotations in core/interfaces.py do not fire), and AUDIT-ARCH-FORGE-AUTH-NO-DASHBOARD guard Brain domain, Router C0 config, and Forge auth layer direction; also guarded by AUDIT-ARCH-ROUTER-CORE-NO-CORTEX; also guarded by AUDIT-ARCH-ROUTER-LOWER-NO-SERVICE; also guarded by AUDIT-ARCH-WORKER-CONFIG-NO-CORE."
```

### finding: get-shield-url-masks-config-failure-as-not-configured

<!-- provenance: Fable:A2-024 -->

```yaml
finding_id: U2-108
category: domain_honesty
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/router/src/contextunity/router/service/shield_client.py
locations:
  - services/router/src/contextunity/router/service/shield_client.py:42
  - services/router/src/contextunity/router/service/shield_client.py:43
  - services/router/src/contextunity/router/service/shield_client.py:120
  - services/router/src/contextunity/router/service/shield_client.py:155
summary: "get_shield_url wraps the Router config read in 'except Exception: return \"\"', so a config load failure is indistinguishable from an unconfigured Shield: shield_get_secret returns None (shield_client.py:120-122) and prompt and provider-key resolution continue as if no secret exists instead of failing closed. The same 'graceful-degrade' marker comment sits at shield_client.py:155 on a branch that raises SecurityError, so the marker does not describe the behavior. syntax.swallowed_error does not report the handler because it returns a literal. AUD-001 DEF-013 covers the missing test for prompt_source.py:50, not this handler."
remediation: "Let the config error propagate (or raise ConfigurationError); return the empty string only when config loads and shield_url is unset."
lint_guard:
  kind: planned_rule
  detail: "Expressible as 'except Exception' whose body is only a return of an empty literal; the scan probe matched 0 sites for that shape, so the pattern needs calibration before a count is trusted."
```

### finding: router-modules-without-production-caller

<!-- provenance: Fable:A2-027 -->

```yaml
finding_id: U2-109
category: domain_honesty
severity: medium
status: active
discovered_at: "2026-12-31"
owner_spec: P-304
owner_task: services-cycles-and-dead-tails-remediation
affected_paths:
  - services/router/src/contextunity/router/modules/providers/rate_limiter.py
  - services/router/src/contextunity/router/utils/retry.py
  - services/router/src/contextunity/router/modules/models/llm/openai_batch.py
  - services/router/src/contextunity/router/modules/models/llm/__init__.py
  - services/router/src/contextunity/router/cortex/subagents/orchestrator.py
locations:
  - services/router/src/contextunity/router/modules/providers/rate_limiter.py:74
  - services/router/src/contextunity/router/modules/providers/rate_limiter.py:100
  - services/router/src/contextunity/router/utils/retry.py:19
  - services/router/src/contextunity/router/modules/models/llm/openai_batch.py:325
  - services/router/src/contextunity/router/modules/models/llm/__init__.py:9
  - services/router/src/contextunity/router/cortex/subagents/orchestrator.py:16
summary: "RateLimiter documents Redis sliding-window throttling per token, tenant and IP, but no file under services, packages or tests constructs it; is_allowed, check_or_raise and get_remaining are unreachable, so no request is ever limited by it. retry_with_backoff_async has no reference in src or tests. OpenAIBatchClient and run_batch_completions are re-exported from llm/__init__.py and reached only from tests. SubAgentOrchestrator is re-exported from cortex/subagents/__init__.py and constructed only in a test."
remediation: "Delete the four modules and their re-exports, or wire each to a production caller with a contract test."
lint_guard:
  kind: rule
  rules:
    - dead_tails.unreachable
    - dead_tails.phantom_tested
  detail: "Built-in rules report rate_limiter.py (5 unreachable), retry.py (1 unreachable), openai_batch.py (2 unreachable, 5 phantom-tested) and orchestrator.py (6 phantom-tested)."
```

### finding: router-execution-legacy-facade-and-test-only-trace-redaction

<!-- provenance: Fable:A2-029 -->

```yaml
finding_id: U2-110
category: architecture
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - services/router/src/contextunity/router/service/mixins/execution/preparation.py
  - services/router/src/contextunity/router/service/mixins/execution/helpers.py
  - services/router/src/contextunity/router/service/mixins/execution/trace_projection.py
  - services/router/tests/unit/test_stream_trace_replay.py
locations:
  - services/router/src/contextunity/router/service/mixins/execution/preparation.py:66
  - services/router/src/contextunity/router/service/mixins/execution/preparation.py:70
  - services/router/src/contextunity/router/service/mixins/execution/helpers.py:82
  - services/router/src/contextunity/router/service/mixins/execution/helpers.py:91
  - services/router/src/contextunity/router/service/mixins/execution/trace_projection.py:109
  - services/router/tests/unit/test_stream_trace_replay.py:108
summary: "preparation.py resolves the project-binding check through helpers._require_project_binding 'so its monkeypatch seam remains live', but no test patches that attribute, so the indirection serves no test and lets any rebinding of a helpers attribute replace the check. call_legacy_build_security_flags has no caller; call_legacy_clean_for_trace is called only by test_stream_trace_replay.py:108, so that test asserts redaction on a path production does not run. R-104 R14 names preparation.py and helpers.py, and trace_projection.py is inside R-104 owners (services/router/src/contextunity/router/). test_stream_trace_replay.py is outside R-104 owners, which list five exact unit test files."
remediation: "Fold the trampolines into their owners, delete the call_legacy_* helpers and the unused trace_projection functions, and point the redaction test at the production redaction path. Precondition: amend R-104 owners and the router-dead-code-layering-and-perf scope to admit services/router/tests/unit/test_stream_trace_replay.py before call_legacy_clean_for_trace is deleted, because that deletion requires the test edit."
lint_guard:
  kind: rule
  rules:
    - dead_tails.unreachable
    - dead_tails.phantom_tested
  detail: "Built-in rules report helpers.py:82 and trace_projection.py:197 as unreachable and helpers.py:91 plus four trace_projection.py callables as phantom-tested."
```

### finding: forge-dashboard-swallows-brain-rpc-failures

<!-- provenance: Astra:AB11 -->

```yaml
finding_id: U2-111
category: domain_honesty
severity: medium
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/sdk/clients/brain/admin.py
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py
  - services/forge/src/contextunity/forge/dashboard/routes.py
  - services/forge/src/contextunity/forge/data/brain_admin_client.py
locations:
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py:60
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py:101
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py:130
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py:205
  - services/forge/src/contextunity/forge/dashboard/pages/builders.py:223
  - services/forge/src/contextunity/forge/dashboard/routes.py:320
  - services/forge/src/contextunity/forge/data/brain_admin_client.py:379
  - packages/core/src/contextunity/core/sdk/clients/brain/admin.py:177
summary: "F-001 F4: a Brain analytics RPC failure through the parallel Forge admin client yields zero dashboard metrics and HTTP 200 with empty chart arrays, indistinguishable from no traces."
remediation: "Consume the SDK client and propagate an explicit unavailable result to the HTTP boundary. (Candidate owner spec(s) F-001 do not cover all affected_paths; keep planned until scope is aligned or split.)"
lint_guard:
  kind: not_lintable
  detail: "Zero-FP ast_grep rule on services/forge/src/contextunity/forge/dashboard/pages/ forbidding log_page_fallback(...) once F-001 replaces silent fallbacks with explicit error states, paired with forbid_dependency banning retired forge.data.brain_admin_client imports."
```

### finding: core-access-manager-is-an-uncalled-second-authorization-api

<!-- provenance: Fable:A2-028 -->

```yaml
finding_id: U2-112
category: hygiene
severity: low
status: active
discovered_at: "2026-12-31"
owner_spec: P-304
owner_task: core-cli-and-sdk-lint-remediation
affected_paths:
  - packages/core/src/contextunity/core/authz/access_manager.py
  - packages/core/src/contextunity/core/authz/__init__.py
locations:
  - packages/core/src/contextunity/core/authz/access_manager.py:37
  - packages/core/src/contextunity/core/authz/__init__.py:18
summary: "AccessManager is exported from contextunity.core.authz with Brain-specific defaults (read_permission 'brain:read', write_permission 'brain:write') beside authz.engine.authorize. It has no caller in packages, services or tests, and its docstring names two tokens modules that no longer exist. A new caller would get an untested parallel policy path."
remediation: "Delete access_manager.py and its export."
lint_guard:
  kind: rule
  rules:
    - dead_tails.unreachable
  detail: "Built-in rule reports the 4 verify_* methods of access_manager.py as unreachable production callables."
```

### finding: brain-graph-enrichment-import-cycle-held-by-import-order

<!-- provenance: Fable:A2-044 -->

```yaml
finding_id: U2-113
category: architecture
severity: low
status: active
discovered_at: "2026-12-31"
owner_spec: P-304
owner_task: services-cycles-and-dead-tails-remediation
affected_paths:
  - services/brain/src/contextunity/brain/graph_enrichment/_models.py
  - services/brain/src/contextunity/brain/graph_enrichment/_source_snapshot.py
locations:
  - services/brain/src/contextunity/brain/graph_enrichment/_models.py:98
  - services/brain/src/contextunity/brain/graph_enrichment/_source_snapshot.py:14
summary: "_models.py imports _source_snapshot at line 98 with '# noqa: E402' while _source_snapshot.py:14 imports names from _models. The pair loads only when _models is imported first and both names are bound above line 98; reordering the package imports or moving either name fails at import. The 70-module SCC rooted at core/__init__.py is the eager-import item owned by P-205 K14."
remediation: "Move the shared constants and SourceVisibility to a leaf module both files import."
lint_guard:
  kind: rule
  rules:
    - cycles.scc
  detail: "Built-in rule reports the 2-node cycle at graph_enrichment/_models.py (4 SCCs workspace-wide)."
```

### finding: executor-election-import-fails-open-to-noop-lease

<!-- provenance: Fable:A2-045 -->

```yaml
finding_id: U2-114
category: reliability
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py
  - packages/core/src/contextunity/core/sdk/bootstrap/election.py
locations:
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py:41
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py:81
  - packages/core/src/contextunity/core/sdk/bootstrap/api.py:85
  - packages/core/src/contextunity/core/sdk/bootstrap/election.py:77
summary: "claim_executor_lease loads the sibling module contextunity.core.sdk.bootstrap.election through import_module and, on ModuleNotFoundError for that name, returns a no-op lease. election.py ships in the same package, so the 'optional provider' branch runs only when the wheel is mis-packaged; then every process receives a no-op lease and starts its own executor, disabling ADR-0020 single-worker election without an error. The string import also hides the call edge from the graph."
remediation: "Import election directly and fail closed when it is missing."
lint_guard:
  kind: not_lintable
  detail: "Packaging-dependent branch; guard with a bootstrap test in packages/core/tests/sdk asserting claim_executor_lease raises when the election module is unavailable."
```

### finding: get-core-config-names-three-different-singletons

<!-- provenance: Fable:A2-046 -->

```yaml
finding_id: U2-115
category: architecture
severity: low
status: planned
discovered_at: "2026-12-31"
affected_paths:
  - packages/core/src/contextunity/core/config/factory.py
  - services/router/src/contextunity/router/core/config/main.py
  - services/brain/src/contextunity/brain/core/config/main.py
  - services/router/src/contextunity/router/service/registration_auth.py
locations:
  - packages/core/src/contextunity/core/config/factory.py:219
  - services/router/src/contextunity/router/core/config/main.py:393
  - services/brain/src/contextunity/brain/core/config/main.py:380
  - services/router/src/contextunity/router/service/registration_auth.py:47
  - services/router/src/contextunity/router/service/registration_auth.py:70
summary: "contextunity.core.config.get_core_config returns SharedConfig, while Router and Brain bind the same name to their service registry ('get_core_config = _registry.get'); Shield and Worker name theirs get_config. The import path alone decides which config a caller gets, and registration_auth.py imports both variants in one function (lines 47 and 70)."
remediation: "Rename the Router and Brain accessors to get_config and update callers."
lint_guard:
  kind: rule
  rules:
    - ARCH-CONFIG-NO-GET-CORE-CONFIG-ALIAS
  detail: "Warn ratchet on 'get_core_config = ...' outside packages/core; 2 live hits (router and brain config/main.py)."
```

### finding: router-ships-test-only-toon-evaluation-module

<!-- provenance: Fable:A2-047 -->

```yaml
finding_id: U2-116
category: hygiene
severity: low
status: active
discovered_at: "2026-12-31"
owner_spec: R-501
owner_task: core-toon-codec-and-router-context-projection
affected_paths:
  - services/router/src/contextunity/router/toon_evaluation.py
locations:
  - services/router/src/contextunity/router/toon_evaluation.py:1
  - services/router/src/contextunity/router/toon_evaluation.py:6
summary: "toon_evaluation.py states 'Test-only standard-TOON feasibility receipts; never a Router runtime selector' and imports subprocess. Its only importers are four test modules. A 375-line test harness with subprocess access is installed with contextunity-router and counts as production surface for lint, typing and security review. R-501 lists the file in owners and in the core-toon-codec-and-router-context-projection scope, and R-104 leaves it to R-501."
remediation: "R-501 promotes the logic into ContextProjection or deletes the module, so that no evaluation-only module stays under src/. If the module is deleted or moved, first amend R-501 owners to admit the four importing test modules (services/router/tests/unit/test_toon_evaluation.py, services/router/tests/models/test_providers.py, tests/integration/router/test_toon_evaluation_live.py, tests/integration_inproc/test_router_toon_evaluation.py); they are outside R-501 owners today."
lint_guard:
  kind: rule
  rules:
    - dead_tails.phantom_tested
  detail: "Built-in rule reports 8 phantom-tested callables in toon_evaluation.py."
```

### finding: router-classifier-adapters-clone-parsing-and-usage-code

<!-- provenance: Fable:A2-048 -->

```yaml
finding_id: U2-117
category: hygiene
severity: low
status: active
discovered_at: "2026-12-31"
owner_spec: P-304
owner_task: services-cycles-and-dead-tails-remediation
affected_paths:
  - services/router/src/contextunity/router/modules/models/classifier/jev.py
  - services/router/src/contextunity/router/modules/models/classifier/subq.py
  - services/router/src/contextunity/router/modules/models/classifier/openai.py
locations:
  - services/router/src/contextunity/router/modules/models/classifier/jev.py:127
  - services/router/src/contextunity/router/modules/models/classifier/jev.py:175
  - services/router/src/contextunity/router/modules/models/classifier/jev.py:258
  - services/router/src/contextunity/router/modules/models/classifier/openai.py:288
summary: "The three classifier adapters carry separate copies of response parsing and usage accounting: _parse_response (81 similar lines, jev.py:175), _post (47 lines, jev.py:127), _usage (33 lines across three files) and the _token_count and _probability helpers. A wire-format fix must be applied three times."
remediation: "Extract one shared classifier transport and usage module that the three adapters call."
lint_guard:
  kind: rule
  rules:
    - duplicates.similar
    - duplicates.signature_homonym
  detail: "Built-in rules report the similar clones and same-signature free functions across jev.py, subq.py and openai.py."
```

### finding: cli-eager-router-import-on-startup

<!-- provenance: Astra:AB15 -->

```yaml
finding_id: U2-118
category: architecture
severity: low
status: active
discovered_at: "2026-12-31"
owner_spec: P-103
owner_task: contextunity-mounts-installed-service-commands
affected_paths:
  - packages/cli/pyproject.toml
  - packages/cli/src/contextunity/cli/commands/router.py
  - packages/cli/src/contextunity/cli/main.py
locations:
  - packages/cli/src/contextunity/cli/main.py:25
  - packages/cli/src/contextunity/cli/commands/router.py:11
  - packages/cli/src/contextunity/cli/commands/router.py:48
  - packages/cli/pyproject.toml:14
summary: "ADR-0024 X2 explicit migration exception: the CLI eagerly imports Router before command selection, so even unrelated commands require the Router package. Current packaging installs it unconditionally."
remediation: "Move the catalog command into Router’s installed group as specified by P-103."
lint_guard:
  kind: not_lintable
  detail: "Existing forbid_dependency rule ARCH-CLI-ISOLATION (.acdd/lint/rules.yaml:73-86); remove 'packages/cli/src/contextunity/cli/commands/router.py' from exclude_paths at P-103 cutover (retaining cli/local/* exclusions for P-104)."
```

### finding: shield-package-init-loads-retired-subsystems

<!-- provenance: Astra:AB16 -->

```yaml
finding_id: U2-119
category: architecture
severity: low
status: completed
discovered_at: "2026-12-31"
verified_in: "S-003 (81d74919): compliance, delegation and policy modules and their package exports are deleted, verified by the retired-module imports in services/shield/tests/test_config.py."
owner_spec: S-003
owner_task: rpc-error-status-and-dead-module-removal
affected_paths:
  - services/shield/src/contextunity/shield/__init__.py
  - services/shield/src/contextunity/shield/delegation.py
locations:
  - services/shield/src/contextunity/shield/__init__.py:47
  - services/shield/src/contextunity/shield/__init__.py:51
  - services/shield/src/contextunity/shield/__init__.py:68
  - services/shield/src/contextunity/shield/__init__.py:102
  - services/shield/src/contextunity/shield/delegation.py:252
summary: "S9: Shield package initialization loads and publishes three retired subsystems even for unrelated submodule imports. Indexed production imports/calls into these three modules come only from the package facade; delegation.py alone has 636 production lines."
remediation: "Remove the retired exports and modules under S-003 after external-use review."
lint_guard:
  kind: not_lintable
  detail: "Built-in dead_tails.phantom_tested catches test-only production modules once __init__.py re-exports are dropped; add a post-S-003 forbid_dependency rule preventing re-introduction of contextunity.shield.{compliance,delegation,policy} imports in services/shield/src/."
```
