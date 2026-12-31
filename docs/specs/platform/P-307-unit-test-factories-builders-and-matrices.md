---
id: P-307
title: "Unit Test Factories, Protocol Fakes, and Parametrized Matrices"
spec: contract
doc_type: contract
status: planned
services:
  - core
  - router
  - brain
release: "0.14"
depends_on:
  - P-305
  - P-309
  - P-001
  - R-103
  - P-004
guidance:
  hitl: pro
owners:
  - services/router/tests/unit/_factories/
  - services/brain/tests/_factories/
  - services/router/tests/unit/cortex/
  - services/router/tests/unit/models/
  - services/router/tests/unit/test_execute_tool.py
  - services/router/tests/unit/test_stream_executors.py
  - services/brain/tests/
  - packages/core/tests/
  - docs/architecture/testing-standards.md
  - TESTS.md
invariants:
  - "INV-TEST-CANONICAL-FIXTURES: Repeated unit test fakes and payload builders shared by >= 2 test modules live in typed _factories/ modules reusing contextunity.core.testing where domain types are shared, with zero single-caller wrappers."
  - "INV-TEST-UNIT-NO-RAW-GRPC: Unit suites under packages/core/tests/, services/router/tests/unit/, and services/brain/tests/ remain isolated from raw gRPC servers/sockets and preserve all behavioral edge-case coverage when consolidated into parametrized matrices."
acceptance_criteria:
  - "AC-1: GIVEN repeated _Fake* classes and inline manifest/execution/budget/trace dicts across Router and Brain unit suites WHEN typed _factories/ modules are introduced THEN every exported helper has >= 2 callers, typed signatures (zero Any/cast), and reuses contextunity.core.testing builders where applicable."
  - "AC-2: GIVEN oversized Router cortex unit suites (test_classify.py 1,867 LOC, test_brain_executors.py 678 LOC, test_secure_node_lifecycle.py 615 LOC, test_node_executors_agent.py) WHEN consolidated onto @pytest.mark.parametrize matrices and shared fakes THEN all behavioral cases pass with zero lost edge cases and zero syntax.weakened_assertion regressions."
  - "AC-3: GIVEN Router models/tools unit suites (test_execute_tool.py 1,421 LOC, test_budget.py 1,323 LOC, test_retry_executor.py 859 LOC) and Brain/Core unit suites WHEN consolidated onto shared factories and contract matrices THEN all owner pytest lanes pass with net duplicate reduction."
  - "AC-4: GIVEN TESTS.md, docs/architecture/testing-standards.md, and test_memory_injection_retrieval_formatting.py:231 WHEN updated THEN all links, anchors, and symbol citations pass acdd docs check."
required_skills:
  - acdd
  - contract-planning
  - test-suite-rules
  - code-quality
---

# Unit Test Factories, Protocol Fakes, and Parametrized Matrices

## Outcome and Purpose

Consolidate repeated mocks, local `_Fake*` classes, inline manifest/execution/budget/trace dicts,
and copy-pasted unit test scenarios across `services/router/tests/unit/`, `services/brain/tests/`,
and `packages/core/tests/` into typed `_factories/` modules and `@pytest.mark.parametrize` matrices
per [ADR-0025](../../adr/0025-unified-testing-architecture-harnesses-factories-and-lint-guards.md).
Decomposition follows **domain cohesion and duplication pain**, never arbitrary LOC quotas.

## Quantified Baseline and Target

- Oversized Router unit test suites (`test_classify.py`: `1,867` LOC; `test_execute_tool.py`: `1,421` LOC; `test_budget.py`: `1,323` LOC; `test_retry_executor.py`: `859` LOC; `test_brain_executors.py`: `678` LOC; `test_secure_node_lifecycle.py`: `615` LOC): **consolidated into typed `_factories/` + parametrized matrices with zero lost behavioral assertions** (net LOC reduction).
- Duplicate local `_Fake*` definitions and ad-hoc payload dicts shared by `>= 2` suites: **consolidated into single typed factory owners per service (`services/router/tests/unit/_factories/`, `services/brain/tests/_factories/`)**.
- `syntax.weakened_assertion` and `syntax.test_file_lines_exceeded` hits in touched suites: **`0` regressions; `test_classify.py` brought below the `1,500`-line test-file threshold**.

## Governing Decisions

| Decision | Constraint for this specification |
| --- | --- |
| Sequenced after Wave 0 (`P-309`, `P-001`, `R-103`, `P-004`) | Declaring `depends_on` on Wave 0 eliminates cross-spec scope overlap on `packages/core/tests/`, `services/router/tests/`, and `services/brain/tests/` while keeping Wave 0 fully parallel-safe. |
| Subtask slicing for wide test directories | Each multi-file consolidation task declares disjoint `subtasks` so no single builder pass touches more than 15 files at once. |
| Positive `max_net_loc` floor | Net LOC across consolidation tasks is expected to be negative or small; `max_net_loc` values represent the positive upper ceiling allowed for new factory/matrix additions (`minimum: 1`). |

---

## Tasks in this specification

### task: unit-factory-and-fake-catalog

```yaml
task_ref: unit-factory-and-fake-catalog
target: "Audit and consolidate repeated fakes/builders (MagicMock hotspots, local _Fake*, repeated manifest/execution/budget/trace dicts) across services/router/tests/unit/ and services/brain/tests/ into typed _factories/ modules reusing contextunity.core.testing wherever domain types are shared (zero single-caller wrappers)"
contract_revision: 1
max_net_loc: 400
depends_on: []
tags: [default]
scope:
  - services/router/tests/unit/_factories/
  - services/brain/tests/_factories/
status: planned
invariants:
  - "INV-TEST-CANONICAL-FIXTURES"
acceptance_criteria:
  - "GIVEN repeated fakes and payload dicts identified across >=2 unit test modules WHEN typed _factories/ modules are authored THEN every helper has typed signatures (zero Any/cast), reuses contextunity.core.testing where applicable, and is wired into >=2 callers by the downstream consolidation tasks."
```

### task: consolidate-router-cortex-unit-matrices

```yaml
task_ref: consolidate-router-cortex-unit-matrices
target: "Convert duplicated scenarios in test_classify.py (1,867 LOC), test_brain_executors.py (678 LOC), test_secure_node_lifecycle.py (615 LOC), and test_node_executors_agent.py onto @pytest.mark.parametrize matrices and shared fakes; split only along genuine multi-domain seams"
contract_revision: 1
max_net_loc: 300
depends_on:
  - unit-factory-and-fake-catalog
tags: [default]
scope:
  - services/router/tests/unit/cortex/
status: planned
invariants:
  - "INV-TEST-CANONICAL-FIXTURES"
  - "INV-TEST-UNIT-NO-RAW-GRPC"
acceptance_criteria:
  - "GIVEN services/router/tests/unit/cortex/ WHEN pytest runs on the consolidated suites THEN all behavioral cases are preserved in parametrized matrices using shared factories, test_classify.py drops below 1,500 lines, and all tests pass."
subtasks:
  - subtask_ref: cortex-classify-matrix
    title: "Consolidate test_classify.py onto shared factories and parametrized matrices (< 1,500 lines)"
  - subtask_ref: cortex-executors-and-security-matrices
    title: "Consolidate test_brain_executors.py, test_secure_node_lifecycle.py, and test_node_executors_agent.py onto shared factories"
```

### task: consolidate-router-models-and-tools-unit-matrices

```yaml
task_ref: consolidate-router-models-and-tools-unit-matrices
target: "Consolidate test_execute_tool.py (1,421 LOC), test_budget.py (1,323 LOC), and test_retry_executor.py (859 LOC) onto shared factories and contract matrices"
contract_revision: 1
max_net_loc: 300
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
  - "INV-TEST-UNIT-NO-RAW-GRPC"
acceptance_criteria:
  - "GIVEN the router models and tool unit suites WHEN pytest runs THEN all consolidated matrices pass with zero lost edge-case coverage."
subtasks:
  - subtask_ref: router-models-budget-retry-matrices
    title: "Consolidate services/router/tests/unit/models/ (test_budget.py, test_retry_executor.py) onto shared factories"
  - subtask_ref: router-tools-stream-matrices
    title: "Consolidate test_execute_tool.py and test_stream_executors.py onto shared factories"
```

### task: consolidate-brain-and-core-unit-matrices

```yaml
task_ref: consolidate-brain-and-core-unit-matrices
target: "Consolidate repeated storage/handler fakes and payload factories in services/brain/tests/ and packages/core/tests/"
contract_revision: 1
max_net_loc: 300
depends_on:
  - unit-factory-and-fake-catalog
tags: [default]
scope:
  - services/brain/tests/
  - packages/core/tests/
status: planned
invariants:
  - "INV-TEST-CANONICAL-FIXTURES"
  - "INV-TEST-UNIT-NO-RAW-GRPC"
acceptance_criteria:
  - "GIVEN services/brain/tests/ and packages/core/tests/ WHEN pytest runs THEN shared fakes and parametrized matrices pass with zero regressions."
subtasks:
  - subtask_ref: brain-unit-matrices
    title: "Consolidate services/brain/tests/ storage and handler suites onto _factories/ and parametrized matrices"
  - subtask_ref: core-unit-matrices
    title: "Consolidate packages/core/tests/ suites onto shared contextunity.core.testing builders and matrices"
```

### task: unit-standards-and-docs-reconciliation

```yaml
task_ref: unit-standards-and-docs-reconciliation
target: "Update TESTS.md and docs/architecture/testing-standards.md with canonical unit factory coordinates and matrix patterns, and update the stale docstring in services/router/tests/unit/cortex/test_memory_injection_retrieval_formatting.py:231 (deferred #131)"
contract_revision: 1
max_net_loc: 150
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
