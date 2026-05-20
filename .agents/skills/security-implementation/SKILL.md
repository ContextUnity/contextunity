---
name: security-implementation
description: "Use this skill to implement, modify, and verify gRPC service authorization interceptors, token scope checks, and Shield policies."
---

# Security Verification Skill (Procedural Workflow)

Use this skill when implementing or modifying service authorization logic, handling credentials/tokens, or writing integrations with Shield. Follow the invariants defined in [security-model.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/security-model.md).

## Steps

1. **Verify Token & Capability Handling**:
   - Trace the gRPC interceptors or handlers to verify that incoming requests are bound to a verified `ContextToken`.
   - Ensure the required capability scope checks are performed at the service boundary.
   - Confirm that no raw/inline HMAC or signature parsing is implemented; rely on `contextunity.core.token_utils`.

2. **Sanitize Logging**:
   - Scan all newly added or modified log statements.
   - Verify that any token strings, API keys, or credentials are wrapped in `safe_log_value` or completely redacted to avoid credential leakage.

3. **Verify Shield Compliance**:
   - Run the Shield test suite to confirm that permission enforcement functions correctly:
     ```bash
     uv run pytest services/shield/tests/
     ```

4. **Verify Overall Conformance**:
   - Confirm changes did not break core security boundaries by running:
     ```bash
     uv run pytest tests/test_architecture_conformance.py
     ```
