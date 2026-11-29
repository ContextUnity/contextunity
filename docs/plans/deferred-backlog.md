---
id: deferred-backlog
title: "Deferred findings and cross-domain backlog"
doc_type: plan
status: planned
services:
  - core
  - router
---

# Deferred findings and cross-domain backlog

Area: `core` (deferred).

Central registry for out-of-scope defects, technical debt, and architectural findings discovered during task execution or reviews that cannot be fixed under the discovering task's authority.

## Governance rules

1. **Record on discovery**: When a builder or reviewer discovers a defect outside the task's declared scope, they must not perform an unauthorized cross-domain edit. Instead, record the finding here with domain, location, failure condition, and discovering task.
2. **Review before admission**: Milestone and contract authors must check this backlog for open findings in their owning domain and include them in upcoming milestones.
3. **Prune on closure**: When a finding is admitted into an active milestone scope or verified fixed in code, remove its entry from this file.

## Active Findings

_No active deferred findings (`DEF-001` is tracked in [P-101](../milestones/P-101-cli-diagnostics-manifest-and-stream-hygiene.md) and `DEF-002` is tracked in [P-001](../milestones/P-001-token-identity-unification.md); `DEF-003`–`DEF-005` were resolved and removed)._
