---
title: "Codebase Audits (docs/specs/audit/)"
doc_type: guide
---

# Codebase Audits (`docs/specs/audit/`)

Structured codebase audit specifications (`AUD-NNN-*.md`) validated against
[`.acdd/specs/audit.yaml`](../../../.acdd/specs/audit.yaml) and authored via
[`.acdd/workflows/audit.yaml`](../../../.acdd/workflows/audit.yaml).

- Active findings carry `status: active` with `owner_spec` (or `status: planned` when unassigned) and a mandatory `lint_guard`.
- `blueprint_synthesis` surfaces open findings intersecting a spec's `owners:`/`scope:` via `specs.audits`.
- `integration_review` verifies live fixes and `0` violations on backing `lint_guard.rules` for every finding owned by the active spec.
- `handoff` flips verified findings to `status: completed` with `verified_in`, archiving an `AUD-*.md` file to `docs/specs/audit/archive/` once all its findings are closed.
