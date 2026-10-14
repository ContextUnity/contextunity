---
title: "Deferred findings and cross-domain backlog"
doc_type: plan
status: deferred
area: core
---

# Deferred findings and cross-domain backlog

Central registry for out-of-scope defects, technical debt, and architectural findings discovered during task execution or reviews that cannot be fixed under the discovering task's authority.

## Governance rules

1. **Record on discovery**: When a builder or reviewer discovers a defect outside the task's declared scope, they must not perform an unauthorized cross-domain edit. Instead, record the finding here with domain, location, failure condition, and discovering task.
2. **Review before admission**: Milestone and contract authors must check this backlog for open findings in their owning domain and include them in upcoming milestones.
3. **Prune on closure**: When a finding is admitted into an active milestone scope or verified fixed in code, remove its entry from this file.

## Active Findings

| ID | Domain | Location | Discovered In | Description | Target Milestone |
|---|---|---|---|---|---|
| DEF-001 | router | `services/router/src/contextunity/router/service/mixins/stream.py:64` | `contextunity/P-201:bidi-wire-digest` | Stream registration leak before auth in `stream.py` | R-102 |

### DEF-001: Router auth-denial stream cleanup leak
- **Domain**: `router`
- **Discovered by**: `contextunity/P-201:bidi-wire-digest`
- **Location**: `services/router/src/contextunity/router/service/mixins/stream.py:64`
- **Problem**: Unauthenticated gRPC stream calls register via `track_stream()`, but abort with `UNAUTHENTICATED` before entering `try/finally`. The queue and `asyncio.Event` leak in memory, causing `Event is bound to a different event loop` on subsequent `drain_all()` in multi-loop tests.
- **Fix direction**: Move authentication check before `track_stream()`, or wrap `track_stream()` with an immediate `try/finally` untrack block.
