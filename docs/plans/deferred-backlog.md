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

`DEF-001` is tracked in [P-101](../milestones/P-101-cli-diagnostics-manifest-and-stream-hygiene.md) and `DEF-002` in [P-001](../milestones/P-001-token-identity-unification.md). The platform findings of the 2026-12-03 audit are admitted into milestones; the entries below have no platform owner.

### DEF-006: host projects pin stale or missing platform packages

- **Domain**: sibling host projects under `projects/` (not part of this repository).
- **Location**: the library project pins `core>=0.8.1` and imports `contextunity.base.*` (renamed to the KB extension); the ethicalstylist project pins `>=0.7.0`; the nszu project references nonexistent paths and its manifest fails validation on `router.config.policy`.
- **Failure condition**: those projects do not install or validate against the current lockstep platform release.
- **Discovering source**: audit 2026-12-03 (`X4`).
- **Owner action**: each project repository fixes its pins and manifest; the platform side is covered by the extension compatibility contract `BKL-CORE-012`.
