---
id: P-305
title: "Core Testing SDK (contextunity.core.testing) and Extension Inheritance Proof"
doc_type: contract
status: planned
services:
  - core
release: "0.14"
owners:
  - packages/core/src/contextunity/core/testing/
  - packages/core/tests/
  - tests/integration_inproc/
  - tests/contracts/
  - docs/adr/
  - docs/architecture/testing-standards.md
  - TESTS.md
depends_on:
  - P-306
invariants:
  - "INV-TEST-EXTENSION-SDK-BOUNDARY"
  - "INV-TEST-CANONICAL-FIXTURES"
---

# Core Testing SDK (`contextunity.core.testing`) and Extension Inheritance Proof

## Outcome and Purpose

Extensions and platform suites import shared registration bundle builders, terminal trace
factories, and HMAC project-auth helpers from `contextunity.core.testing` instead of copying
private `tests/` helpers or installing platform service packages (`services/router`,
`services/brain`), per
[ADR-0025](../adr/0025-unified-testing-architecture-harnesses-factories-and-lint-guards.md).
Service harnesses (`RouterHarness`, `BrainHarness`) remain internal to the platform monorepo
under `tests/integration_inproc/`.

## Boundaries

- `contextunity.core.testing` is the sole published testing subpackage. It imports only
  `contextunity.core` and existing Core dependencies — zero new Core dependencies, zero optional
  extras, and zero upward imports (`ARCH-CORE-LEAF`).
- Helpers shorten test setup by calling existing Core functions as they are. They contain no
  runtime rules, no servers, no fake services, and require no changes in production code.
- `contextunity.core.testing` owns:
  - Transport-free builders: [`ManifestBundleBuilder`](../../packages/core/src/contextunity/core/testing/bundle.py),
    [`terminal_trace`](../../packages/core/src/contextunity/core/testing/traces.py), and
    [`terminal_trace_with_artifact_user`](../../packages/core/src/contextunity/core/testing/traces.py).
  - Project auth setup helpers: [`project_auth`](../../packages/core/src/contextunity/core/testing/auth.py)
    (context manager binding project identity and `HmacBackend` with exception-safe restoration)
    and [`mint_project_token`](../../packages/core/src/contextunity/core/testing/auth.py)
    (project-bound token minting through `TokenBuilder`).
- Service-internal harnesses (`RouterHarness` backed by `DispatcherService`, `BrainHarness` backed
  by `BrainService`) stay under `tests/integration_inproc/` and out of the published interface.
- `tests/integration_inproc/router/harness.py` re-exports `ManifestBundleBuilder` from
  `contextunity.core.testing`, and `BrainHarness` + trace tests import `terminal_trace` and
  `terminal_trace_with_artifact_user` from `contextunity.core.testing`.
- Changes in extension repositories are out of scope (tracked in `EC-005`, `BS-006`, `TR-003`).

## Edge cases

| Condition | Expected outcome |
| --- | --- |
| `contextunity.core.testing` imported with only `contextunity-core` installed | Import succeeds with zero service packages installed |
| Production module imports `contextunity.core.testing` | Lint fails on `INV-TEST-EXTENSION-SDK-BOUNDARY` |
| Caller mutates a built bundle from `ManifestBundleBuilder` | The builder and later builds are unaffected |
| Manifest with Shield enabled passes through `ManifestBundleBuilder` | `services.shield.enabled` is preserved unchanged in the built bundle |
| Test exits `project_auth` normally or via exception | Prior project identity and signing backend are restored (`BEFORE == AFTER`) |

---

## Tasks in this milestone

### task: core-testing-builders

```yaml
task_ref: core-testing-builders
target: "Move ManifestBundleBuilder and the terminal trace factories into contextunity.core.testing and point RouterHarness, BrainHarness, and trace importers at it"
contract_revision: 3
depends_on: []
tags: [default]
scope:
  - packages/core/src/contextunity/core/testing/
  - packages/core/tests/
  - tests/integration_inproc/
  - docs/architecture/testing-standards.md
status: planned
invariants:
  - "INV-TEST-EXTENSION-SDK-BOUNDARY"
  - "INV-TEST-CANONICAL-FIXTURES"
acceptance_criteria:
  - "GIVEN an environment with only contextunity-core installed WHEN contextunity.core.testing is imported THEN ManifestBundleBuilder, terminal_trace, and terminal_trace_with_artifact_user are available without a new Core dependency."
  - "GIVEN the in-process suites WHEN they run against the moved builders THEN they pass, tests/integration_inproc/trace_terminal_harness.py is removed, and one definition of each builder exists in the repository."
```

### task: core-testing-project-auth

```yaml
task_ref: core-testing-project-auth
target: "Add project_auth and mint_project_token to contextunity.core.testing, adopt them in in-process tests, and prove Shield-enabled bundles pass through ManifestBundleBuilder unchanged"
contract_revision: 6
depends_on:
  - core-testing-builders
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
  - "GIVEN project_auth WHEN a block exits normally or raises THEN the prior project identity and signing backend are restored cleanly."
  - "GIVEN mint_project_token WHEN called inside project_auth or with explicit overrides THEN it mints a project-bound ContextToken through TokenBuilder."
  - "GIVEN ManifestBundleBuilder with Shield enabled in services WHEN build() runs THEN the built bundle carries the Shield service entry unchanged."
  - "GIVEN tests/integration_inproc/worker/conftest.py, tests/integration_inproc/router_registration_push_support.py, and tests/integration_inproc/worker/test_trace_artifact_archive_inproc.py WHEN they use the helper THEN they are shorter and their suites pass."
  - "GIVEN packages/core/src/contextunity/core/testing/ WHEN ruff, basedpyright --warnings, and acdd lint --categories arch,syntax,docs --severity error run THEN all pass with zero services.* imports."
```

### task: extension-inheritance-proof-and-docs

```yaml
task_ref: extension-inheritance-proof-and-docs
target: "Prove the built contextunity-core wheel from an extension's position without services/router or services/brain installed, verify INV-TEST-EXTENSION-SDK-BOUNDARY, document the published coordinates, and accept ADR-0025"
contract_revision: 4
depends_on:
  - core-testing-project-auth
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
  - "GIVEN a wheel built from packages/core and installed outside the monorepo source tree with neither contextunity-router nor contextunity-brain installed WHEN a sample extension test imports ManifestBundleBuilder, terminal_trace, project_auth, and mint_project_token from contextunity.core.testing THEN it passes without importing any tests.* or services.* module."
  - "GIVEN a production module that imports contextunity.core.testing WHEN acdd lint --categories arch --severity error runs THEN it fails on INV-TEST-EXTENSION-SDK-BOUNDARY; without that import it passes."
  - "GIVEN the updated documents WHEN acdd docs check runs THEN every link resolves and ADR-0025 is accepted in its file and in docs/adr/index.md."
```
