# Service Contract Audit Report

Generated during Shield + Zero integration finalization.

## Scope

Comprehensive audit of all 8 ContextUnity services:
- contextcore (kernel)
- contextbrain (knowledge store)
- contextrouter (agent orchestration)
- contextcommerce (PIM)
- contextworker (background tasks)
- contextshield (AI firewall)
- contextzero (privacy proxy)
- contextview (admin dashboard — not audited, frontend-only)

## Findings

### 🔴 Critical: Stale Root-Level Proto Stubs

**Problem**: Root-level `brain_pb2_grpc.py` and `router_pb2_grpc.py` in `contextcore/` were stale copies missing newer RPCs:
- `brain_pb2_grpc`: Missing `CheckNewsPostExists` (added in v4.7)
- `router_pb2_grpc`: Missing `ExecuteDispatcher`, `StreamDispatcher` (added for dispatcher agent)

**Root Cause**: `compile_protos.sh` generated to `generated/` but never copied to root for backward compatibility.

**Fix**: Updated `compile_protos.sh` to copy brain, commerce, context_unit, router, worker stubs from `generated/` to root after compilation. Ran `compile_protos.sh` to sync.

### 🟡 Warning: shield_pb2 and zero_pb2 Not in Root

~~Shield and zero protos only exist in `contextcore/generated/` (not root).~~ **RESOLVED**: `generated/` directory removed. All 8 services now compile directly to `contextcore/` root. Single import path: `from contextcore import X_pb2_grpc`.

### ✅ Shield.check() API Verified

Confirmed that:
- `Shield.check(user_input=..., context=...)` is the canonical API
- `Shield.scan()` does NOT exist (was a previous documentation error)
- Router tools correctly call `shield.check()` not `shield.scan()`
- `SecurityGuard.check_input()` wraps Shield correctly

### ✅ Token Lifecycle Verified

Full lifecycle tested:
- `TokenBuilder.mint_root()` → `serialize_token()` → `parse_token_string()` → `TokenBuilder.verify()`
- Wire format: `kid.payload_b64.signature` (3 dot-separated parts)
- Attenuation preserves token_id, reduces permissions
- Attenuation cannot escalate TTL

### ✅ ContextUnit Roundtrip Verified

Tested Pydantic ↔ Protobuf roundtrip for:
- Basic payload (strings, numbers)
- Nested dicts and arrays in payload
- SecurityScopes (read/write)
- Chain of thought (CotStep array)
- UnitMetrics (latency, cost, tokens)
- Empty payload

### ✅ All Proto RPCs Verified

| Service | Proto | Expected RPCs | Status |
|---------|-------|--------------|--------|
| BrainService | brain.proto | 13 | ✅ (after fix) |
| RouterService | router.proto | 4 | ✅ (after fix) |
| CommerceService | commerce.proto | 8 | ✅ |
| WorkerService | worker.proto | 3 | ✅ |
| ShieldService | shield.proto | 8 | ✅ |
| ZeroService | zero.proto | 6 | ✅ |
| AdminService | admin.proto | 18 | ✅ |

### ✅ Export Consistency Verified

All `__all__` exports are importable for:
- contextcore (49 exports)
- contextshield (all exports)
- contextzero (all exports)
- contextrouter (version + lazy exports)
- contextrouter.modules.tools (6 exports)

### ✅ Cross-Service Type Identity Verified

- `contextcore.ContextUnit` is the same class across all import paths
- `contextcore.ContextToken` is the same class across all import paths
- `contextcore.SecurityScopes` is the same class across all import paths
- `contextshield.policy.PolicyEngine` correctly uses `contextcore.tokens.ContextToken`

## Test Coverage

| Test File | Tests | Status |
|-----------|-------|--------|
| `test_service_contracts.py` (NEW) | 78 | ✅ All pass |
| `test_privacy_security_integration.py` | 43 | ✅ All pass |
| contextcore tests | 149 | ✅ All pass |
| contextshield tests | 180 | ✅ All pass (8 skipped) |
| contextzero tests | 108 | ✅ All pass (2 skipped) |

**Total: 558 tests passing**

## Artifacts Created

1. `services/contextrouter/tests/unit/test_service_contracts.py` — 78 contract tests
2. `.agent/skills/service_contracts/SKILL.md` — API contract documentation skill
3. `plans/integration/contract_audit_report.md` — this report

## Recommendations

1. **Add shield_pb2 / zero_pb2 to root exports** when services mature (currently generated-only, which is fine)
2. **Run contract tests in CI** — they catch exactly the kind of stale-stub bugs that are hard to detect otherwise
3. **Add compile_protos.sh to CI pre-test step** to ensure stubs are always up to date
4. **Add admin_pb2 to root exports and compile_protos.sh** — ContextView already implements AdminService (9 of 18 RPCs), but `admin_pb2_grpc` is only in `generated/`. Adding it to root exports (like brain/router/commerce/worker) would make `from contextcore import admin_pb2_grpc` work and eliminate the fallback import logic in `contextview/service/server.py`
