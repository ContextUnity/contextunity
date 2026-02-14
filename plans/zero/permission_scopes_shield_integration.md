# contextzero: permission scopes and shield integration

## status

active — remaining items from privacy proxy implementation

## summary

ContextZero's core pipeline is complete (anonymize/deanonymize, persona engine, gRPC, LangGraph graph, Router tools, 108 tests). This plan tracks the remaining security and integration hardening.

## 1. deanonymize permission scope

### current state

- `Permissions.ZERO_ANONYMIZE = "zero:anonymize"` exists in Core
- No `zero:deanonymize` permission exists
- ZeroServicer gRPC RPCs do not check token permissions before executing

### tasks

1. Add `ZERO_DEANONYMIZE = "zero:deanonymize"` to `Permissions` class in `contextcore/permissions.py`
2. Add `ZERO_CHECK_PII = "zero:check_pii"` for the PII scanning RPC
3. Add all three to `DEFAULT_PERMISSIONS` and `NAMESPACE_PROFILES` (admin+system)
4. Add permission checks in `ZeroServicer` for each RPC:
   - `Anonymize` → requires `zero:anonymize`
   - `Deanonymize` → requires `zero:deanonymize`
   - `CheckPii` → requires `zero:check_pii`
   - `CreatePersona`, `DestroySession` → requires `zero:anonymize` (session management)
   - `GetAuditTrail` → requires `zero:audit` (new permission)
5. Add `ZERO_AUDIT = "zero:audit"` to Permissions
6. Update Core tests for new permissions
7. Update Zero tests for permission enforcement

### files to modify

- `services/contextcore/src/contextcore/permissions.py` — add permissions
- `services/contextzero/src/contextzero/service/__init__.py` — add interceptor/checks
- `services/contextcore/tests/test_permissions.py` — new permission tests
- `services/contextzero/tests/` — enforcement tests

## 2. shield policy integration

### current state

- Shield's `PolicyEngine` can evaluate policies for any service
- Zero does not consult Shield before anonymizing/forwarding
- No automatic masking triggered by Shield policy outcomes

### tasks

1. Add optional Shield check before `forward` node in LangGraph pipeline
2. If Shield policy says DENY for the content → block before LLM call
3. If Shield policy says CONFIRM → route through HITL (same pattern as Dispatcher)
4. Add `CONTEXTZERO_SHIELD_ENABLED` config flag (default: false)
5. Add tests for Shield-gated pipeline

### files to modify

- `services/contextzero/src/contextzero/graph.py` — add shield_check node
- `services/contextzero/src/contextzero/config.py` — add shield config
- `services/contextzero/tests/` — integration tests

## 3. audit provenance in traces

### current state

- Zero's `audit_node` records session-level audit data
- Audit data does not flow into Brain traces

### tasks

1. Add `brain.log_trace()` call in audit_node with anonymization metadata
2. Include: session_id, pii_entities_found, pii_entities_masked, persona_applied
3. Ensure no raw PII leaks into trace metadata (only counts and entity types)

### files to modify

- `services/contextzero/src/contextzero/graph.py` — audit_node enrichment

## 4. voice morphing (future — not started)

Deferred. No implementation path defined yet. Placeholder for audio DSP pipeline.

## done criteria

- [ ] All Zero gRPC RPCs enforce token permissions
- [ ] `zero:deanonymize`, `zero:check_pii`, `zero:audit` exist in Core
- [ ] Shield policy gate works in privacy pipeline (optional, flag-controlled)
- [ ] Audit node logs trace to Brain
- [ ] No raw PII in trace metadata
- [ ] All new functionality has tests
