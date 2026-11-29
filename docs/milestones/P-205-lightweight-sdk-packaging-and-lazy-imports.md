---
id: P-205
title: "Lightweight Project SDK Packaging, Lazy Imports, and Core Boundary Separation"
doc_type: contract
status: planned
services:
  - core
  - django
  - cli
release: "0.8"
owners:
  - packages/core/pyproject.toml
  - packages/core/src/contextunity/core/__init__.py
  - packages/core/src/contextunity/core/sdk/__init__.py
  - packages/sdk/
  - packages/contextunity/
  - packages/django/pyproject.toml
depends_on:
  - P-001
  - P-101
invariants:
  - "INV-SDK-LIGHTWEIGHT-INSTALL: Host projects installing the project-facing SDK do not pull CLI-only dependencies (typer, rich) or eagerly import server-only Brain/Shield/Worker internals on module load."
  - "INV-SINGLE-CONTRACT-OWNER: Protobuf definitions, shared types, exceptions, and signing contracts retain one canonical source owner (contextunity-core) with zero duplicated generated stubs or Core-to-SDK import cycles."
  - "INV-UMBRELLA-LOCKSTEP: The umbrella 'contextunity' PyPI metapackage contains zero duplicated runtime logic, pins workspace packages in lockstep (==X.Y.Z), installs CLI + SDK by default, and exposes explicit [local], [django], and [all] extras."
---

# Lightweight Project SDK Packaging, Lazy Imports, Umbrella Metapackage, and Core Boundary Separation

## Outcome and Purpose

Ensure external host projects (such as Traverse and external SDK consumers) install a lightweight, fast-importing client library without pulling CLI dependencies or server-internal modules, while giving developers a single-command `pip install contextunity` onboarding surface and keeping one canonical owner for `.proto` contracts, shared types, exceptions, and signing primitives (distilled from `M-platform-core-sdk-package-separation`).

1. **Remove CLI bloat and eager server imports from `contextunity-core`**: move `typer`/`rich` to an optional `[cli]` extra and eliminate eager cross-layer imports in `core/__init__.py` and `core/sdk/__init__.py`.
2. **Separate project-facing `contextunity-sdk` distribution**: cleanly extract project integration (`sdk/bootstrap`, `sdk/streaming`, `sdk/toolkit`, `sdk/clients`, optional Django adapter) onto a thin wheel depending on shared `contextunity-core` contracts, with zero import cycles and verified isolated wheel install tests.
3. **Ship umbrella `contextunity` PyPI metapackage**: add a thin `packages/contextunity/` distribution pinning `contextunity-cli` + `contextunity-sdk` in lockstep (`==X.Y.Z`) with `[local]` (all 5 services for `contextunity local up`), `[django]`, and `[all]` extras.

---

## Tasks in this milestone

### task: core-lazy-imports-and-optional-cli-extra

```yaml
task_ref: core-lazy-imports-and-optional-cli-extra
target: "Move typer/rich out of required contextunity-core dependencies into optional [cli] extra and replace eager server imports in core/__init__.py and core/sdk/__init__.py"
contract_revision: 1
depends_on:
  - P-001
  - P-101
tags: [default]
scope:
  - packages/core/pyproject.toml
  - packages/core/src/contextunity/core/__init__.py
  - packages/core/src/contextunity/core/sdk/__init__.py
  - packages/core/tests/test_lazy_imports.py
status: planned
invariants:
  - "INV-SDK-LIGHTWEIGHT-INSTALL"
acceptance_criteria:
  - "GIVEN a clean environment installing contextunity-core without the [cli] extra WHEN importing contextunity.core.sdk THEN neither typer, rich, nor server-only Brain/Shield/Worker modules are imported."
  - "GIVEN contextunity-core[cli] installed WHEN running core CLI entrypoints THEN existing CLI commands continue working unchanged."
subtasks:
  - subtask_ref: optional-cli-dependencies
    title: "Move typer/rich to optional [cli] extra in packages/core/pyproject.toml and update workspace consumers"
  - subtask_ref: lazy-core-sdk-exports
    title: "Remove eager server-internal imports from core/__init__.py and core/sdk/__init__.py with import-isolation tests"
```

### task: sdk-package-extraction-and-wheel-proof

```yaml
task_ref: sdk-package-extraction-and-wheel-proof
target: "Extract project-facing SDK package boundary over canonical contextunity-core shared contracts and verify clean wheel installation across host and service consumers"
contract_revision: 1
depends_on:
  - core-lazy-imports-and-optional-cli-extra
tags: [default]
scope:
  - packages/core/pyproject.toml
  - packages/sdk/
  - packages/django/pyproject.toml
  - tests/contracts/test_sdk_packaging.py
status: planned
invariants:
  - "INV-SDK-LIGHTWEIGHT-INSTALL"
  - "INV-SINGLE-CONTRACT-OWNER"
acceptance_criteria:
  - "GIVEN clean isolated wheel builds of contextunity-core and contextunity-sdk WHEN installed in a standalone host environment without editable workspace leakage THEN client bootstrap, HMAC/Shield token handling, federated tools, and BiDi streaming pass with zero Core-to-SDK cycles."
  - "GIVEN existing services and extensions WHEN running architecture conformance and core/sdk contract tests THEN protobuf, shared type, and exception identity remain single-owned."
subtasks:
  - subtask_ref: inventory-and-move-project-sdk
    title: "Classify service-consumed vs project-facing modules under core/sdk and extract contextunity-sdk package"
  - subtask_ref: isolated-wheel-contract-verification
    title: "Add isolated wheel install, import-time, and cross-package contract identity verification tests"
```

### task: umbrella-contextunity-metapackage

```yaml
task_ref: umbrella-contextunity-metapackage
target: "Add thin lockstep umbrella PyPI metapackage 'contextunity' (CLI + SDK default, [local]/[django]/[all] extras) and update lockstep release documentation"
contract_revision: 1
depends_on:
  - sdk-package-extraction-and-wheel-proof
tags: [default]
scope:
  - packages/contextunity/
  - docs/development/release.md
  - tests/contracts/test_metapackage_wheel.py
status: planned
invariants:
  - "INV-UMBRELLA-LOCKSTEP"
acceptance_criteria:
  - "GIVEN isolated wheel builds WHEN installing contextunity, contextunity[local], and contextunity[django] THEN base install pulls only lockstep contextunity-cli + contextunity-sdk, [local] adds all five local services for contextunity local up, and zero runtime modules are duplicated."
subtasks:
  - subtask_ref: metapackage-pyproject-and-release-docs
    title: "Create packages/contextunity/pyproject.toml with lockstep pins and [local]/[django]/[all] extras and document it in release.md"
  - subtask_ref: metapackage-wheel-install-test
    title: "Add isolated wheel resolution contract test verifying base and extra dependency sets"
```
