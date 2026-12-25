---
id: P-307
title: "Unit Test Factories, Protocol Fakes, and Parametrized Matrices"
doc_type: contract
status: planned
services:
  - core
  - router
  - brain
release: "0.14"
owners:
  - packages/core/tests/
  - services/router/tests/
  - services/brain/tests/
  - docs/architecture/testing-standards.md
  - TESTS.md
depends_on:
  - P-305
invariants:
  - "INV-TEST-CANONICAL-FIXTURES"
  - "INV-TEST-UNIT-NO-RAW-GRPC"
---

# Unit Test Factories, Protocol Fakes, and Parametrized Matrices

## Outcome and Purpose

Consolidate repeated mocks, local `_Fake*` classes, inline manifest/execution/budget/trace dicts,
and copy-pasted unit test scenarios across `services/router/tests/unit/`, `services/brain/tests/`,
and `packages/core/tests/` into typed `_factories/` modules and `@pytest.mark.parametrize` matrices
per [ADR-0025](../adr/0025-unified-testing-architecture-harnesses-factories-and-lint-guards.md).
Decomposition follows **domain cohesion and duplication pain**, never arbitrary LOC quotas.

---

## Tasks in this milestone

### task: unit-factory-and-fake-catalog

```yaml
task_ref: unit-factory-and-fake-catalog
target: "Audit and consolidate repeated fakes/builders (MagicMock hotspots, local _Fake*, repeated manifest/execution/budget/trace dicts) across services/router/tests/unit/ and services/brain/tests/ into typed _factories/ modules reusing contextunity.core.testing wherever domain types are shared (zero single-caller wrappers)"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - services/router/tests/unit/_factories/
  - services/brain/tests/_factories/
status: planned
invariants:
  - "INV-TEST-CANONICAL-FIXTURES"
acceptance_criteria:
  - "GIVEN repeated fakes and payload dicts shared by >=2 unit test modules WHEN _factories/ modules are introduced THEN each helper has typed signatures, zero single-caller wrappers, and reuses contextunity.core.testing where applicable."
```

### task: consolidate-router-cortex-unit-matrices

```yaml
task_ref: consolidate-router-cortex-unit-matrices
target: "Convert duplicated scenarios in test_classify.py (1,867 LOC), test_brain_executors.py (678 LOC), test_secure_node_lifecycle.py (615 LOC), and test_node_executors_agent.py onto @pytest.mark.parametrize matrices and shared fakes; split only along genuine multi-domain seams"
contract_revision: 1
depends_on:
  - unit-factory-and-fake-catalog
tags: [default]
scope:
  - services/router/tests/unit/cortex/
status: planned
invariants:
  - "INV-TEST-CANONICAL-FIXTURES"
acceptance_criteria:
  - "GIVEN services/router/tests/unit/cortex/ WHEN pytest runs on the consolidated suites THEN all behavioral cases are preserved in parametrized matrices using shared factories and pass."
```

### task: consolidate-router-models-and-tools-unit-matrices

```yaml
task_ref: consolidate-router-models-and-tools-unit-matrices
target: "Consolidate test_execute_tool.py (1,421 LOC), test_budget.py (1,323 LOC), and test_retry_executor.py (859 LOC) onto shared factories and contract matrices"
contract_revision: 1
depends_on:
  - unit-factory-and-fake-catalog
tags: [default]
scope:
  - services/router/tests/unit/models/
  - services/router/tests/unit/test_execute_tool.py
  - services/router/tests/unit/test_stream_executors.py
status: planned
invariants:
  - "INV-TEST-CANONICAL-FIXTURES"
acceptance_criteria:
  - "GIVEN the router models and tool unit suites WHEN pytest runs THEN all consolidated matrices pass with zero lost edge-case coverage."
```

### task: consolidate-brain-and-core-unit-matrices

```yaml
task_ref: consolidate-brain-and-core-unit-matrices
target: "Consolidate repeated storage/handler fakes and payload factories in services/brain/tests/ and packages/core/tests/"
contract_revision: 1
depends_on:
  - unit-factory-and-fake-catalog
tags: [default]
scope:
  - services/brain/tests/
  - packages/core/tests/
status: planned
invariants:
  - "INV-TEST-CANONICAL-FIXTURES"
acceptance_criteria:
  - "GIVEN services/brain/tests/ and packages/core/tests/ WHEN pytest runs THEN shared fakes and parametrized matrices pass with zero regressions."
```

### task: unit-standards-and-docs-reconciliation

```yaml
task_ref: unit-standards-and-docs-reconciliation
target: "Update TESTS.md and docs/architecture/testing-standards.md with canonical unit factory coordinates and matrix patterns, and update the stale docstring in services/router/tests/unit/cortex/test_memory_injection_retrieval_formatting.py:231 (deferred #131)"
contract_revision: 1
depends_on:
  - consolidate-router-cortex-unit-matrices
  - consolidate-router-models-and-tools-unit-matrices
  - consolidate-brain-and-core-unit-matrices
tags: [default]
scope:
  - docs/architecture/testing-standards.md
  - TESTS.md
  - services/router/tests/unit/cortex/test_memory_injection_retrieval_formatting.py
status: planned
invariants:
  - "INV-TEST-CANONICAL-FIXTURES"
acceptance_criteria:
  - "GIVEN the updated docs and docstring WHEN acdd docs check runs THEN all links, anchors, and symbol references resolve cleanly."
```
