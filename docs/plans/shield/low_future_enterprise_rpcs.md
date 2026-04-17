# Shield — Future Enterprise RPCs

**Initiative**: `services/shield/`
**Priority**: Low
**Status**: 📋 Roadmap
**Date**: 2026-04-17

## Context

Shield's `shield.proto` defines 6 RPCs that have no production implementation. They were added as proto stubs during initial service scaffolding. The proto definitions are **retained** (proto stability rule: append-only, never delete) but the Python stub implementations have been removed — gRPC auto-returns `UNIMPLEMENTED` for any caller.

This plan documents their intended future use cases.

## RPC Catalog

### EvaluatePolicy *(Planned — Platform Tool)*

**Proto definition** (shield.proto:21-24):
```protobuf
rpc EvaluatePolicy(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
// Request: {token_id, permissions, tenant_id, operation, resource, context?: {...}}
// Response: {allowed, reason, matched_policy, evaluation_ms}
```

**Planned usage**: Router platform tool `shield_evaluate_policy` (documented in `plans/router/done/high_graph_compiler.md:155`). Would allow LangGraph agents to request authorization decisions from Shield's `PolicyEngine` during graph execution.

**Backing code**: `shield/policy.py` (PolicyEngine, BaseCondition), `shield/delegation.py` (DelegationChain).

### CheckCompliance *(Planned — Platform Tool)*

**Proto definition** (shield.proto:26-29):
```protobuf
rpc CheckCompliance(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
// Request: {standards?: ["soc2","gdpr","hipaa","pci_dss"]}
// Response: {passed, score, findings: [...], summary}
```

**Planned usage**: Router platform tool `shield_check_compliance` (documented in `plans/router/done/high_graph_compiler.md:156`). Would run posture validation against compliance frameworks.

**Backing code**: `shield/compliance.py` (SOC2, GDPR, HIPAA, PCI DSS framework stubs).

### RecordAudit *(Future — Audit Trail)*

**Proto definition** (shield.proto:31-34):
```protobuf
rpc RecordAudit(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
// Request: {event_type, description, actor?, tenant?, metadata?: {...}}
// Response: {recorded: true, event_id}
```

**Intended usage**: Centralized audit event recording from any service. Would write to `shield/audit.py` (AuditTrail, JSON-lines events).

**Backing code**: `shield/audit.py` exists but is not wired to the RPC.

### MintToken *(Future — Centralized Minting)*

**Proto definition** (shield.proto:36-39):
```protobuf
rpc MintToken(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
// Request: {permissions: [...], tenant_ids?: [...], ttl_s, user_ctx?: {...}}
// Response: {token_id, permissions, allowed_tenants, exp_unix, revocation_id}
```

**Current reality**: Token minting is fully local via `contextunity.core.tokens.TokenBuilder.mint_root()`. No service calls Shield for minting.

**Future use case**: Enterprise centralized token authority — Shield as the single minting point with policy-based permission grants and audit logging. Would eliminate the need for per-service `CU_PROJECT_SECRET`.

### VerifyToken *(Superseded — Local Verification)*

**Proto definition** (shield.proto:41-44):
```protobuf
rpc VerifyToken(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
// Request: {token_id, required_permission, tenant_id?}
// Response: {valid, reason?}
```

**Current reality**: Token verification is 100% local. Every service runs `verify_token_string()` from `contextunity.core.token_utils` using the signing backend. Public keys are distributed via Redis. **Zero callers** in the codebase use this RPC.

**Future use case**: Enterprise centralized validation with revocation list checking + real-time audit. Only needed if local verification proves insufficient (e.g., instant revocation propagation < Redis poll interval).

### RevokeToken *(Future — Centralized Revocation)*

**Proto definition** (shield.proto:46-49):
```protobuf
rpc RevokeToken(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
// Request: {revocation_id}
// Response: {revoked: true}
```

**Backing code**: `shield/revocation.py` (RevocationStore with Redis O(1) lookup) exists but is not wired to the RPC.

**Future use case**: Remote revocation API — allow any authorized service to immediately revoke a token via gRPC instead of directly writing to Redis.

## Implementation Priority

When Enterprise features are needed:
1. `EvaluatePolicy` + `CheckCompliance` — highest priority (already planned as platform tools)
2. `RecordAudit` — moderate (audit trail infra exists)
3. `RevokeToken` — moderate (RevocationStore exists, just needs wiring)
4. `MintToken` — low (local minting works fine)
5. `VerifyToken` — lowest (local verification is architecturally superior for latency)
