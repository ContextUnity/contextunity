---
name: security-implementation
description: "Use this skill to implement, modify, and verify gRPC service authorization interceptors, token scope checks, and Shield policies."
---

# Security Verification Skill (Procedural Workflow)

Use this skill when implementing or modifying service authorization logic, handling credentials/tokens, or writing integrations with Shield. Follow the invariants defined in [security-model.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/security-model.md).

## 0. Architecture DoD for security seams

Per [TASK_DEFINITION_OF_DONE.md](../../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md): a feature that opens files, accepts paths, or emits events is **not done** until fail-closed security is in the **runtime path** (not “later”).

Minimum for path/file/config catalogs:
- Allowlist of roots (operator-controlled); reject traversal / out-of-root
- Size / budget caps before full read
- Tenant/token fail-closed where the feature is multi-tenant
- Event/log payloads: no free-form user content without redaction

Do not mark the task done if security is “known low risk” but unenforced.

## Steps

1. **Verify Token & Capability Handling**:
   - Trace the gRPC interceptors or handlers to verify that incoming requests are bound to a verified `ContextToken`.
   - Ensure the required capability scope checks are performed at the service boundary.
   - Confirm that no raw/inline HMAC or signature parsing is implemented; rely on `contextunity.core.token_utils`.
   - **`invocation_metadata` normalization** (`ServicePermissionInterceptor` / `_metadata_as_dict`):
     must accept **any iterable of `(key, value)` pairs** — real gRPC uses `tuple` or
     `grpc.aio.Metadata`, not only `list`. Never gate on `is_object_list()` alone.
   - After interceptor changes, run:
     ```bash
     uv run pytest packages/core/tests/test_security.py -q
     ```
     New tests must parametrize metadata as `list`, `tuple`, and `grpc.aio.Metadata`
     (see `_METADATA_KINDS` in that file).

2. **Sanitize Logging**:
   - Scan all newly added or modified log statements.
   - Verify that any token strings, API keys, or credentials are wrapped in `safe_log_value` or completely redacted to avoid credential leakage.

3. **Verify Shield Compliance**:
   - Run the Shield test suite to confirm that permission enforcement functions correctly:
     ```bash
     uv run pytest services/shield/tests/
     ```
   - Preserve Shield secret namespace contracts:
     - API-key reads require `shield:secrets:read:{tenant}/api_keys/{suffix}`.
     - Prompt reads require coarse `shield:secrets:read`, tenant scope, verified project ownership, and `agent_id=node:{project}:{node}`.
     - Bootstrap writes use coarse `shield:secrets:write`; do not add per-prompt read/write scopes.

4. **Verify Overall Conformance**:
   - Confirm changes did not break core security boundaries by running:
     ```bash
     uv run pytest tests/test_architecture_conformance.py
     ```
