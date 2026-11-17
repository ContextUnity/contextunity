---
id: PLAN-002
title: "Deferred findings and cross-domain backlog"
doc_type: plan
profile: in_place
status: planned
---

# Deferred findings and cross-domain backlog

Area: `core` (deferred).

Central registry for out-of-scope defects, technical debt, and architectural findings discovered during task execution or reviews that cannot be fixed under the discovering task's authority.

## Governance rules

1. **Record on discovery**: When a builder or reviewer discovers a defect outside the task's declared scope, they must not perform an unauthorized cross-domain edit. Instead, record the finding here with domain, location, failure condition, and discovering task.
2. **Review before admission**: Milestone and contract authors must check this backlog for open findings in their owning domain and include them in upcoming milestones.
3. **Prune on closure**: When a finding is admitted into an active milestone scope or verified fixed in code, remove its entry from this file.

## Active Findings

| ID | Domain | Location | Discovered In | Description | Target Milestone |
|---|---|---|---|---|---|
| DEF-001 | router | `services/router/src/contextunity/router/service/mixins/stream.py:64` | `contextunity/P-201:bidi-wire-digest` | Handler cleanup leak reproduced without the production auth interceptor; production reachability unconfirmed | Router follow-up; no R-102 blocking admission |
| DEF-002 | core / router | `tokens.py:224`, `runtime_evidence_identity.py:26`, `run_evidence.py:337`, `evidence_validation.py:13` | `contextunity/R-102:execute-tool-durable-traces` verification | Valid URL-safe token IDs beginning with `_` or `-` fail service principal validation | [P-001](../milestones/P-001-token-identity-unification.md) (planned) |

### DEF-001: Router auth-denial stream cleanup leak
- **Domain**: `router`
- **Discovered by**: `contextunity/P-201:bidi-wire-digest`
- **Location**: `services/router/src/contextunity/router/service/mixins/stream.py:64`
- **Problem**: When the handler runs without a verified auth context, it registers via `track_stream()`, then aborts with `UNAUTHENTICATED` before entering `try/finally`. The queue and `asyncio.Event` remain registered, causing `Event is bound to a different event loop` on subsequent `drain_all()` in multi-loop tests.
- **Reachability**: Reproduced on a test server without `RouterPermissionInterceptor`. The normal Router server installs that interceptor, which rejects missing or invalid tokens before invoking the handler. A production reproduction is not established. The other ten streaming RPC handlers do not use this stream registry; the inspected auth-denial paths show no equivalent registration leak.
- **Disposition**: Deferred handler-cleanup defect, not a blocker for R-102 handoff. Track production reachability separately from the test-server reproduction.
- **Fix direction**: Move authentication check before `track_stream()`, or wrap `track_stream()` with an immediate `try/finally` untrack block.

### DEF-002: Issued token ID rejected as a service principal

- **Domain**: `core` / `router`.
- **Discovered in**: R-102 verification of `contextunity/R-102:execute-tool-durable-traces`.
- **Locations**: Core `packages/core/src/contextunity/core/tokens.py`,
  `TokenBuilder.mint_root`; Router
  `services/router/src/contextunity/router/service/mixins/execution/runtime_evidence_identity.py`,
  `_resolve_principal_id`; and
  `services/router/src/contextunity/router/modules/observability/run_evidence.py`,
  `ExecutionIdentity`, through `evidence_validation.py`, `validate_canonical_identifier`.
- **Failure condition**: A verified token has no `user_id` and its generated
  `token_id` starts with `_` or `-`. Core's URL-safe generator permits these
  characters; the evidence identifier grammar requires an initial ASCII letter
  or digit. Router preserves the verified token ID as `principal_id`, then
  evidence construction raises `ValueError`. Ordinary service execution can
  fail with `INVALID_ARGUMENT`; protected capture can return that error before
  its intended `PERMISSION_DENIED` denial.
- **Evidence**: The unmodified root in-process lane recorded 432 passed and one
  failure in
  `tests/integration_inproc/test_runtime_evidence_trace_roundtrip.py::test_execute_tool_rpc_persists_redacted_trace_and_requires_trace_write[service-best-effort-capture-denied]`
  (Lean-CTX archive `3fe854f1434783fb`, Forge R-102 blackboard message 1369).
  A temporary deterministic extension reproduced the same mismatch; its tests
  and validator repair were reverted at the user's request. Passing results
  from that reverted repair do not prove the current source is fixed.
- **Disposition**: Open, deferred by explicit user decision. P-001 is planned;
  retain this entry until active admission or verified repair.
- **Target**: `contextunity/P-001:principal-token-identity-alignment`.
  Align principal validation with token issuance and the agreed UUID transition
  policy. Preserve verified IDs verbatim, nullable service trace user identity,
  and denial before execution for both protected-capture modes without a user.
