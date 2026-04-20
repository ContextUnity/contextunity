# ContextShield — Service Hardening

**Initiative**: `services/shield/`
**Priority**: High
**Status**: 📋 Planning
**Date**: 2026-04-17
**Source**: Security scan verification (2026-04-17)

## 1. Context & Goal

Resolve input validation gaps and configuration hardening issues discovered during security review. Stub RPCs have been removed (gRPC returns `UNIMPLEMENTED` automatically). Future Enterprise RPCs are tracked separately in [low_future_enterprise_rpcs.md](./low_future_enterprise_rpcs.md).

## 2. Boundaries & Invariants

- All changes in `services/shield/src/contextunity/shield/`
- Must not break existing production RPCs (`Scan`, `PutSecret`, `GetSecret`, etc.)
- Proto definitions are preserved (append-only stability rule)

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Input Validation Hardening

- [ ] **1.1** Add path validation to `GetSecret`: reject `..`, restrict chars to `[a-zA-Z0-9/_.-]`, enforce max depth 4
- [x] **1.2** `_validate_tenant_access` is now async + fail-closed: missing token → `UNAUTHENTICATED`, missing/mismatched `tenant_id` → `PERMISSION_DENIED`. No silent passthrough remains. *(2026-04-19, see `services/shield/src/contextunity/shield/service/shield_service.py`)*
- [x] **1.3** Tenant access tests cover `UNAUTHENTICATED` and mismatch paths (`services/shield/tests/test_tenant_access.py`). Path traversal tests still pending under **1.1**.

### Phase 2: Fail-Closed Enterprise Mode
*Cross-service: requires Router config change.*

- [ ] **2.1** Add `shield_check_mode` config option to Router: `fail_open` (default, open-source) vs `fail_closed` (enterprise)
- [ ] **2.2** When `fail_closed`: Shield RPC failure → block request with `503 Shield Unavailable`
- [ ] **2.3** Document in Router AGENTS.md and Shield AGENTS.md

## 4. Completed (2026-04-17)

- [x] **Removed 6 stub RPCs** from `shield_service.py` (`VerifyToken`, `MintToken`, `EvaluatePolicy`, `CheckCompliance`, `RecordAudit`, `RevokeToken`) — gRPC auto-returns `UNIMPLEMENTED`
- [x] **Removed dead entries** from `RPC_PERMISSION_MAP` in interceptors
- [x] **Updated AGENTS.md** — gRPC table shows only production RPCs, unimplemented RPCs documented with roadmap link
- [x] **Created roadmap** — `low_future_enterprise_rpcs.md` with proto definitions, intended use cases, and backing code for each future RPC
