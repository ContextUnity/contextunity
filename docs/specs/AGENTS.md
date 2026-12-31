---
title: "Specification Authoring & Governance (docs/specs/)"
doc_type: guide
---

# Specification Authoring & Governance (`docs/specs/`)

This guide defines the `SpecDocument` contract format and domain-level governance
enforced across `docs/specs/` under `.acdd/workflows/default.yaml` and `acdd.yaml`.

## 1. Frontmatter Contract

```yaml
---
id: P-001
title: "Concise architectural outcome title"
spec: contract
doc_type: contract
status: planned
services:
  - core
release: "0.6"
depends_on: []
guidance:
  hitl: pro
owners:
  - packages/core/src/contextunity/core/tokens.py
  - packages/core/tests/test_tokens.py
invariants:
  - "INV-EXAMPLE: Testable, self-contained invariant statement."
acceptance_criteria:
  - "AC-1: GIVEN precondition WHEN action THEN observable, quantified outcome."
required_skills:
  - acdd
  - contract-planning
---
```

- Match `id` prefixes to the owning collection directory: `P` in `platform/`, `R` in `router/`, `B` in `brain/`, `S` in `shield/`, `W` in `worker/`, `F` in `forge/`, `AUD` in `audit/`, and backlog items in `backlog/<area>/`.
- Every task `scope:` path MUST be covered by the spec's `owners:` list (`0` `SCOPE_OUTSIDE_OWNERS` warnings in `acdd validate`).
- Active directories hold `planned` or `active` specifications only; terminal `handoff` archives completed specs to `docs/specs/<domain>/archive/`.
- Prefer `<spec_id>:<task_ref>` cross-spec task dependencies whenever a downstream spec depends on one upstream seam rather than an entire spec.

## 2. Task Blocks, Disjoint Waves, and Parallel-Safety Rules

Every task (`### task: <task_ref>`) uses strict `TaskSpecYaml` keys (`task_ref`, `target`, `max_net_loc`, `scope`, `extended_scope`, `depends_on`, `tags`, `invariants`, `acceptance_criteria`, `contract_revision`, `status`, `subtasks`, `receipt`), where `max_net_loc` is a positive integer task field declared in `acdd.yaml`:

1. **Protected paths**: `.acdd/workflows/**`, `.acdd/lint/**`, `pyproject.toml`, and `uv.lock` are protected. Never place broad directories that collide with `protected_paths` in task `scope:`.
2. **Disjoint concurrent waves**: Tasks in the same `depends_on` wave MUST declare 100% disjoint `scope:` paths (`scopes_overlap == false`). Reserve broad directory globs for single-owner seam or terminal reconciliation tasks.
3. **Quantified baseline, decisions, and `max_net_loc`**: Active specs ready for execution carry a `Quantified Baseline and Target` section, a `Governing Decisions` table, top-level behavioral `AC-*`, and explicit integer `max_net_loc` (`<= ~400-500` prod LOC) on every task.
4. **Audit finding adoption & closure**: During `blueprint_synthesis`, inspect `docs/specs/audit/AUD-*.md` for open findings matching `owner_spec` or overlapping `affected_paths`. `integration_review` verifies live fixes and `0` violations on backing `lint_guard.rules`, and `handoff` flips verified findings to `status: completed` with `verified_in`.
5. **Co-evolved documentation and tests**: Admit affected `tests/` and `docs/` files directly in the task's initial `scope:` and `owners:`.
