# Multi-instance Safe State + Operational Guardrails (Pro)

## Problem Statement

When running multiple instances, any per-instance memory becomes:
- correctness bugs (random failures),
- security bugs (revocation not applied everywhere),
- reliability issues (multiple pollers, race conditions).

## Target Architecture

### A. Shared backends for state

- Prefer shared stores for cross-instance state:
  - Postgres or SQLite with durable storage (same ``DatabaseSettings`` as sessions/users)
  - Redis / Memorystore (lower latency, optional upgrade)

### B. Operational guardrails

- **Idempotency**: endpoints and event handlers safe for retries.
- **Leader election / singletons**: anything singleton-like (polling, scheduled jobs) must be:
  - a webhook, or
  - a dedicated job runner, or
  - guarded via distributed lock / leader election.
- **TTL everywhere**: temporary state uses explicit expiration.

## Implementation Steps

### Phase 1 — Eliminate security-critical in-memory state

- Token revocation / blacklist must be shared.

### Phase 2 — Migrate UX-critical in-memory state

- Link codes and similar ephemeral UX state must be shared + TTL.

### Phase 3 — Remove polling conflicts / singleton races

- Switch polling to webhook or isolate to a single runner.

### Phase 4 — Audit remaining in-memory caches

- Inventory, decide per cache:
  - “safe to keep per-instance”
  - “must be shared”
  - “must be removed”

## Security Considerations

- Revocation must be consistent across instances.
- Shared store must have least-privilege IAM and proper TTL cleanup.

## Testing Strategy

- Integration test: simulate “instance A writes, instance B reads”.
- Load test: verify store latency does not become a bottleneck.

## Success Criteria

- No security-critical state is per-instance
- Webhook mode avoids multi-instance polling conflicts
- Cross-instance flows are reliable under retries

## Related Plans

- `/home/oleksii/Projects/contextrouter-plan/pro/mid-multi-instance-scaling.md` (detailed)
