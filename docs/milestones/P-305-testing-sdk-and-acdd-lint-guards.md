---
id: P-305
title: "Co-located Testing SDK (*.testing) and Extension Inheritance Proof"
doc_type: contract
status: planned
services:
  - core
  - router
  - brain
release: "0.14"
owners:
  - packages/core/src/contextunity/core/testing/
  - packages/core/tests/
  - services/router/src/contextunity/router/testing/
  - services/router/pyproject.toml
  - services/brain/src/contextunity/brain/testing/
  - tests/integration_inproc/
  - tests/contracts/
  - docs/adr/
  - docs/architecture/testing-standards.md
  - TESTS.md
depends_on:
  - P-306
invariants:
  - "INV-TEST-EXTENSION-SDK-BOUNDARY"
  - "INV-TEST-INPROC-HARNESS"
  - "INV-TEST-HARNESS-ASSERTION-INTEGRITY"
  - "INV-TEST-CANONICAL-FIXTURES"
---

# Co-located Testing SDK (`*.testing`) and Extension Inheritance Proof

## Outcome and Purpose

Extensions install the canonical builders and in-process harnesses instead of copying private
`tests/` helpers, per
[ADR-0025](../adr/0025-unified-testing-architecture-harnesses-factories-and-lint-guards.md).
The milestone packages the harness interfaces that
[P-306](archive/P-306-inproc-legacy-test-migration-and-ratchet-burn-down.md) settles across the whole
in-process suite.

## Boundaries

- `contextunity.core.testing` holds transport-free builders: `ManifestBundleBuilder`,
  `terminal_trace`, and `terminal_trace_with_artifact_user`. It imports only
  `contextunity.core` and existing Core dependencies.
- `RouterHarness` imports `pytest` and `fakeredis`. Both belong to an optional `testing` extra of
  `contextunity-router`; the runtime dependency list stays unchanged. `BrainHarness` needs no
  extra.
- Role and token presets stay on the harness that owns them. No separate token-preset API or
  generic server base class is introduced.
- Moving a component leaves one implementation. `tests/integration_inproc/{router,brain}/harness.py`
  re-export it; `tests/integration_inproc/trace_terminal_harness.py` is removed and its importers
  use `contextunity.core.testing`.
- A packaged harness does not depend on the test tree. The loopback helpers it needs from
  `tests/integration_inproc/loopback.py`, such as the `open_channel` that `BrainHarness` imports,
  move into the package.
- Harness doubles that replace Router internals (`StaticModelRegistry`, `PromptEvidenceGraph`,
  `RetryAfterCommitTerminalWriter`) stay under `tests/integration_inproc/` and out of the
  published interface.
- `uv.lock` is a protected path. The operator refreshes it for the new extra outside task scope,
  before `extension-inheritance-proof-and-docs` starts.
- Changes in extension repositories are out of scope. Their adoption is planned there.

## Edge cases

| Condition | Expected outcome |
| --- | --- |
| `contextunity.router` imported without the `testing` extra | Import succeeds; no testing module is loaded |
| `contextunity.router.testing` imported without the extra | Import fails with an error that names the `testing` extra |
| `contextunity.core.testing` imported with only Core installed | Import succeeds |
| Production module imports a `*.testing` package | Lint fails on `INV-TEST-EXTENSION-SDK-BOUNDARY` |
| Caller mutates a built bundle | The builder and later builds are unaffected |

---

## Tasks in this milestone

### task: core-testing-builders

```yaml
task_ref: core-testing-builders
target: "Move ManifestBundleBuilder and the terminal trace factories into contextunity.core.testing and point the existing harnesses and trace importers at it"
contract_revision: 2
depends_on: []
tags: [default]
scope:
  - packages/core/src/contextunity/core/testing/
  - packages/core/tests/
  - tests/integration_inproc/
status: planned
invariants:
  - "INV-TEST-EXTENSION-SDK-BOUNDARY"
  - "INV-TEST-CANONICAL-FIXTURES"
acceptance_criteria:
  - "GIVEN an environment with only contextunity-core installed WHEN contextunity.core.testing is imported THEN the bundle builder and both trace factories are available without a new Core dependency."
  - "GIVEN the in-process suites WHEN they run against the moved builders THEN they pass, and one definition of each builder exists in the repository."
```

### task: router-testing-subpackage

```yaml
task_ref: router-testing-subpackage
target: "Move RouterHarness, its role types, and live_registration_store into contextunity.router.testing as cohesive modules, declare the optional testing extra, and leave tests/integration_inproc/router/harness.py as a re-export plus Router-internal doubles"
contract_revision: 2
depends_on:
  - core-testing-builders
tags: [default]
scope:
  - services/router/src/contextunity/router/testing/
  - services/router/pyproject.toml
  - tests/integration_inproc/router/
status: planned
invariants:
  - "INV-TEST-INPROC-HARNESS"
  - "INV-TEST-HARNESS-ASSERTION-INTEGRITY"
  - "INV-TEST-EXTENSION-SDK-BOUNDARY"
acceptance_criteria:
  - "GIVEN RouterHarness imported from contextunity.router.testing and from tests.integration_inproc.router.harness WHEN the two are compared THEN they are the same class and the Router in-process suites pass."
  - "GIVEN contextunity-router installed without the testing extra WHEN contextunity.router.testing is imported THEN it fails with an error naming the extra, while importing contextunity.router succeeds."
  - "GIVEN the packaged modules WHEN basedpyright --warnings and acdd lint --categories arch,syntax --severity error run THEN both pass and no packaged module exceeds 600 lines."
```

### task: brain-testing-subpackage

```yaml
task_ref: brain-testing-subpackage
target: "Move BrainHarness, BrainRole, InMemorySqliteBrainStore, and RecordingBoundaryInterceptor into contextunity.brain.testing and leave tests/integration_inproc/brain/harness.py as a re-export"
contract_revision: 2
depends_on:
  - core-testing-builders
tags: [default]
scope:
  - services/brain/src/contextunity/brain/testing/
  - tests/integration_inproc/brain/
status: planned
invariants:
  - "INV-TEST-INPROC-HARNESS"
  - "INV-TEST-HARNESS-ASSERTION-INTEGRITY"
  - "INV-TEST-EXTENSION-SDK-BOUNDARY"
acceptance_criteria:
  - "GIVEN BrainHarness imported from contextunity.brain.testing and from tests.integration_inproc.brain.harness WHEN the two are compared THEN they are the same class and the Brain in-process suites pass."
  - "GIVEN the packaged modules WHEN basedpyright --warnings and acdd lint --categories arch,syntax --severity error run THEN both pass."
```

### task: extension-inheritance-proof-and-docs

```yaml
task_ref: extension-inheritance-proof-and-docs
target: "Prove the built wheels from an extension's position, remove the re-export modules from HARNESS_OWNER_PATHS, document the published coordinates, and move ADR-0025 to accepted"
contract_revision: 2
depends_on:
  - router-testing-subpackage
  - brain-testing-subpackage
tags: [default]
scope:
  - tests/contracts/
  - docs/architecture/testing-standards.md
  - docs/adr/
  - TESTS.md
status: planned
invariants:
  - "INV-TEST-EXTENSION-SDK-BOUNDARY"
acceptance_criteria:
  - "GIVEN wheels built from core, router, and brain and installed outside the monorepo source tree WHEN a sample extension test builds a bundle, registers it through RouterHarness, and calls BrainHarness THEN it passes without importing any tests.* module."
  - "GIVEN a production module that imports a *.testing package WHEN acdd lint --categories arch --severity error runs THEN it fails on INV-TEST-EXTENSION-SDK-BOUNDARY; without that import it passes."
  - "GIVEN the updated documents WHEN acdd docs check runs THEN every link resolves and ADR-0025 is accepted in its file and in the index."
```
