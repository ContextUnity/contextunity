---
id: P-304
title: Lint Rule Analysis, Rule Fixes, and Full Platform Lint Remediation
doc_type: contract
status: planned
services:
- core
- cli
- router
- brain
- shield
- worker
- forge
release: '0.14'
depends_on:
- P-303
guidance:
  hitl: pro
owners:
- packages/
- services/
- .acdd/lint/
- acdd.yaml
- tests/
- docs/specs/platform/P-304-lint-remediation-and-rule-refinement.md
- .acdd/frameworks/
- docs/
- TESTS.md
invariants:
- 'INV-LINT-RULES-CALIBRATED: Lint rules, .acdd/frameworks/ manifests, and .acdd/lint/ selectors distinguish genuine architectural/code-quality defects from generated protobuf/gRPC stubs, framework entrypoints, and intentional protocol/codec surfaces, with identified rule bugs fixed or tracked upstream.'
- 'INV-CORE-CLI-STRUCTURAL-DEPTH: `packages/core` and `packages/cli` resolve `wide_directory`, redundant JSON/payload helper duplication (`narrowing.py`, `sdk/payload.py`, `types.py`), and `shallow_module` getter/setter surfaces.'
- 'INV-PLATFORM-LINT-CLEAN: All `arch`, `cycles`, `syntax`, `duplicates`, and `dead_tails` findings across `packages/` and `services/` are remediated or explicitly justified, and `acdd lint --categories all` passes with `design_depth` enforced at `error` severity.'
---

# Lint Rule Analysis, Rule Fixes, and Full Platform Lint Remediation

## Outcome and Purpose

`acdd lint --categories all --severity warn` currently reports **2,744 warnings** across `contextunity` (`arch`: `57` — `35` `shallow_module` and `22` `wide_directory`, `cycles`: `13`, `syntax`: `161`, `duplicates`: `316`, `dead_tails`: `2,197`). In `packages/core/src/contextunity/core` alone, 24 of 92 entries are generated `*_pb2*` stubs, while `narrowing.py`, `sdk/payload.py`, and `types.py` expose overlapping helper APIs.

This milestone first analyzes all active lint rules against real repository findings (fixing rule bugs, false positives, and `.acdd/lint/` config), then remediates the structural, cycle, duplication, syntax, and dead-tail findings across `packages/` and `services/`, and finally promotes `design_depth` enforcement to `error`.

---

## Tasks in this milestone

### task: lint-rule-analysis-and-engine-fixes

```yaml
task_ref: lint-rule-analysis-and-engine-fixes
target: "Analyze all remaining lint findings, separate objective rules (arch/cycles/duplicates/syntax) from dead_tails, author .acdd/frameworks/contextunity.toml (subclass_entrypoints, test_context_paths for conftest.py, Textual/Alembic), and align with LN-003 non-fragile dead_tails (EdgeKind::Exports, planned_seams, @property/lambda)"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - .acdd/frameworks/
  - .acdd/lint/
  - acdd.yaml
  - docs/
  - tests/
status: planned
invariants:
  - "INV-LINT-RULES-CALIBRATED"
acceptance_criteria:
  - "GIVEN the full lint inventory across packages/ and services/ WHEN rule analysis completes THEN every rule category has documented false-positive vs true-positive classification, generated protobuf/gRPC exclusions and .acdd/lint/ overrides are configured, and identified rule bugs have regression coverage or upstream fixes verified."
```

### task: core-cli-and-sdk-lint-remediation

```yaml
task_ref: core-cli-and-sdk-lint-remediation
target: "Remediate packages/core and packages/cli lint findings: isolate generated *_pb2* files, group engram_*/grpc_*/sdk/ submodules, unify overlapping narrowing/payload/types helpers, deepen shallow modules, and clear core/cli cycles, syntax, duplicates, and dead_tails"
contract_revision: 1
depends_on:
  - lint-rule-analysis-and-engine-fixes
tags: [default]
scope:
  - packages/core/
  - packages/cli/
  - tests/
status: planned
invariants:
  - "INV-CORE-CLI-STRUCTURAL-DEPTH"
acceptance_criteria:
  - "GIVEN packages/core and packages/cli WHEN acdd lint --categories all runs THEN wide_directory, redundant helper duplication across narrowing.py/sdk/payload.py/types.py, and non-codec shallow_module warnings are resolved with existing contract tests passing."
```

### task: services-cycles-and-dead-tails-remediation

```yaml
task_ref: services-cycles-and-dead-tails-remediation
target: "Remediate remaining arch, 13 cycles, 161 syntax, 316 duplicates, and 2,197 dead_tails warnings across services/ (router, brain, shield, worker, forge)"
contract_revision: 1
depends_on:
  - lint-rule-analysis-and-engine-fixes
tags: [default]
scope:
  - services/
  - tests/
status: planned
invariants:
  - "INV-PLATFORM-LINT-CLEAN"
acceptance_criteria:
  - "GIVEN services/ (router, brain, shield, worker, forge) WHEN acdd lint --categories all runs THEN all 13 module cycles and remaining actionable arch, syntax, duplicates, and dead_tails findings are resolved."
```

### task: lint-error-enforcement-and-zero-baseline-gate

```yaml
task_ref: lint-error-enforcement-and-zero-baseline-gate
target: "Enable design_depth, cycles, and duplicates severity: error in .acdd/lint/ (keeping dead_tails scoped to non-exported internal helpers after LN-003 public-contract + planned-seam protection), audit minimal allow.yaml entries, and verify zero lint errors"
contract_revision: 1
depends_on:
  - core-cli-and-sdk-lint-remediation
  - services-cycles-and-dead-tails-remediation
tags: [default]
scope:
  - .acdd/lint/
  - TESTS.md
status: planned
invariants:
  - "INV-PLATFORM-LINT-CLEAN"
acceptance_criteria:
  - "GIVEN .acdd/lint/ with design_depth severity set to error WHEN acdd lint --categories all runs across the workspace THEN it exits 0 with zero errors and no unapproved baseline suppressions."
```
