# contextzero: permission scopes and audit integration

## status

active — remaining items from privacy proxy implementation

## summary

ContextZero's core pipeline is complete (anonymize/deanonymize, persona engine, gRPC, LangGraph graph, Router tools, 108 tests). This plan tracks the remaining security and observability hardening.

## 1. permission scopes

### current state

- `Permissions.ZERO_ANONYMIZE = "zero:anonymize"` exists in Core
- No `zero:deanonymize` permission exists
- ZeroServicer gRPC RPCs do not check token permissions before executing

### tasks

1. Add `ZERO_DEANONYMIZE = "zero:deanonymize"` to `Permissions` class in `contextcore/permissions.py`
2. Add `ZERO_CHECK_PII = "zero:check_pii"` for the PII scanning RPC
3. Add `ZERO_AUDIT = "zero:audit"` for audit trail access
4. Add all to `DEFAULT_PERMISSIONS` and `NAMESPACE_PROFILES` (admin+system)
5. Add permission checks in `ZeroServicer` for each RPC:
   - `Anonymize` → requires `zero:anonymize`
   - `Deanonymize` → requires `zero:deanonymize`
   - `CheckPii` → requires `zero:check_pii`
   - `CreatePersona`, `DestroySession` → requires `zero:anonymize` (session management)
   - `GetAuditTrail` → requires `zero:audit`
6. Update Core tests for new permissions
7. Update Zero tests for permission enforcement

### files to modify

- `services/contextcore/src/contextcore/permissions.py` — add permissions
- `services/contextzero/src/contextzero/service/__init__.py` — add interceptor/checks
- `services/contextcore/tests/test_permissions.py` — new permission tests
- `services/contextzero/tests/` — enforcement tests

## 2. audit provenance in traces

### current state

- Zero's `audit_node` records session-level audit data
- Audit data does not flow into Brain traces

### tasks

1. Add `brain.log_trace()` call in audit_node with anonymization metadata
2. Include: session_id, pii_entities_found, pii_entities_masked, persona_applied
3. Ensure no raw PII leaks into trace metadata (only counts and entity types)

### files to modify

- `services/contextzero/src/contextzero/graph.py` — audit_node enrichment

## 3. voice morphing (future — not started)

Deferred. No implementation path defined yet. Placeholder for audio DSP pipeline.

## done criteria

- [ ] All Zero gRPC RPCs enforce token permissions
- [ ] `zero:deanonymize`, `zero:check_pii`, `zero:audit` exist in Core
- [ ] Audit node logs trace to Brain
- [ ] No raw PII in trace metadata
- [ ] All new functionality has tests
