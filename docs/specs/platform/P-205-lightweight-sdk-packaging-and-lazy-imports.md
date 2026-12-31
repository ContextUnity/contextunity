---
id: P-205
title: Lightweight Project SDK Packaging, Lazy Imports, and Core Boundary Separation
doc_type: contract
status: planned
services:
- core
- sdk
- django
- brain
- router
release: '0.8'
depends_on:
- P-001
- P-101
- R-104
guidance:
  hitl: pro
owners:
- packages/core/pyproject.toml
- packages/core/src/contextunity/core/__init__.py
- packages/core/src/contextunity/core/sdk/__init__.py
- packages/sdk/
- packages/contextunity/
- packages/django/pyproject.toml
- packages/core/tests/test_lazy_imports.py
- tests/contracts/test_sdk_packaging.py
- docs/development/release.md
- tests/contracts/test_metapackage_wheel.py
- packages/core/src/contextunity/core/manifest/models.py
- packages/core/src/contextunity/core/tokens.py
- packages/core/src/contextunity/core/permissions/
- services/router/src/contextunity/router/service/registration_tools.py
- services/brain/src/contextunity/brain/service/nlp.py
- tests/contracts/test_platform_boundary.py
invariants:
- 'INV-SDK-LIGHTWEIGHT-INSTALL: Host projects installing the project-facing SDK do not pull CLI-only dependencies (typer, rich) or eagerly import server-only Brain/Shield/Worker internals on module load.'
- 'INV-SINGLE-CONTRACT-OWNER: Protobuf definitions, shared types, exceptions, and signing contracts retain one canonical source owner (contextunity-core) with zero duplicated generated stubs or Core-to-SDK import cycles.'
- 'INV-UMBRELLA-LOCKSTEP: The umbrella ''contextunity'' PyPI metapackage contains zero duplicated runtime logic, pins workspace packages in lockstep (==X.Y.Z), installs CLI + SDK by default, and exposes explicit [local], [django], and [all] extras.'
---

# Lightweight Project SDK Packaging, Lazy Imports, Umbrella Metapackage, and Core Boundary Separation

## Outcome and Purpose

Ensure external host projects (such as Traverse and external SDK consumers) install a lightweight, fast-importing client library without pulling CLI dependencies or server-internal modules, while giving developers a single-command `pip install contextunity` onboarding surface and keeping one canonical owner for `.proto` contracts, shared types, exceptions, and signing primitives (distilled from `M-platform-core-sdk-package-separation`).

1. **Remove CLI bloat and eager server imports from `contextunity-core`**: move `typer`/`rich` to an optional `[cli]` extra and eliminate eager cross-layer imports in `core/__init__.py` and `core/sdk/__init__.py`.
2. **Separate project-facing `contextunity-sdk` distribution**: cleanly extract project integration (`sdk/bootstrap`, `sdk/streaming`, `sdk/toolkit`, `sdk/clients`, optional Django adapter) onto a thin wheel depending on shared `contextunity-core` contracts, with zero import cycles and verified isolated wheel install tests.
3. **Ship umbrella `contextunity` PyPI metapackage**: add a thin `packages/contextunity/` distribution pinning `contextunity-cli` + `contextunity-sdk` in lockstep (`==X.Y.Z`) with `[local]` (all 5 services for `contextunity local up`), `[django]`, and `[all]` extras.
4. **Remove extension concepts from Core**: Commerce-specific manifest sections, permission profiles, graph constants, and tool types leave Core so Core stays extension-neutral per [platform boundary](../../architecture/platform-boundary.md).

### Post-P-205 SDK path (binding for later milestones)

- Project-facing runtime moves to `packages/sdk/src/contextunity/sdk/`:
  `bootstrap/`, `streaming/`, `toolkit.py`, `client.py`, and `clients/`
  (`clients/brain/`, `clients/router/`, `clients/shield.py`, `clients/worker.py`,
  and later `clients/forge.py`). Its owner is the `sdk` service in `acdd.yaml`.
- Service-consumed contract models stay in Core under
  `packages/core/src/contextunity/core/sdk/` (`types.py`, `payload.py`,
  `execution_trace*.py`, `interfaces.py`, `protocols/`, and new contract modules
  such as `neuropath.py`, `worker_records.py`, `effects.py`, `snapshot.py`).
- Every milestone after `0.8` that adds a client method scopes
  `packages/sdk/src/contextunity/sdk/clients/...` and depends on P-205.
- Extensions and host projects import clients from `contextunity.sdk`; the
  release notes in `docs/development/release.md` carry the import migration
  table for extension repositories.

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
  - "K14 (core/__init__.py eagerly imports grpc and the SDK): GIVEN a bare import contextunity.core WHEN measured THEN grpc and SDK client modules are not imported."
  - "X3 (protobuf 6.33 vs 7.36, grpcio, Django 5.2 vs 6.0 across locks; Core declares only floors): GIVEN packages/core/pyproject.toml WHEN resolved THEN protobuf and grpcio carry tested upper bounds and every workspace lock resolves one protobuf major."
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
  - "GIVEN the extracted package WHEN inspected THEN bootstrap/, streaming/, toolkit.py, client.py, and clients/ live under packages/sdk/src/contextunity/sdk/ and contract models stay under packages/core/src/contextunity/core/sdk/, matching the post-P-205 path rule above."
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
  - "GIVEN docs/development/release.md WHEN the SDK split ships THEN it lists the old -> new import paths extension repositories must change and the lockstep version they must pin."
subtasks:
  - subtask_ref: metapackage-pyproject-and-release-docs
    title: "Create packages/contextunity/pyproject.toml with lockstep pins and [local]/[django]/[all] extras and document it in release.md"
  - subtask_ref: metapackage-wheel-install-test
    title: "Add isolated wheel resolution contract test verifying base and extra dependency sets"
```

### task: core-extension-concept-removal

```yaml
task_ref: core-extension-concept-removal
target: "Remove Commerce-specific manifest sections, permission profiles, graph constants, and tool types from Core and Router registration in favor of extension-declared generic sections"
contract_revision: 1
depends_on:
  - sdk-package-extraction-and-wheel-proof
  - R-104:router-dead-code-layering-and-perf
tags: [default]
scope:
  - packages/core/src/contextunity/core/manifest/models.py
  - packages/core/src/contextunity/core/tokens.py
  - packages/core/src/contextunity/core/permissions/
  - services/router/src/contextunity/router/service/registration_tools.py
  - services/brain/src/contextunity/brain/service/nlp.py
  - tests/contracts/test_platform_boundary.py
status: planned
invariants:
  - "INV-SINGLE-CONTRACT-OWNER"
acceptance_criteria:
  - "X1 (CommerceSection in manifest models, 'commerce' permission profile, GRAPH_COMMERCE, tool type 'commerce' vs platform-boundary.md): GIVEN Core and Router after cleanup WHEN searched THEN no extension-named section, profile, graph constant, or tool type remains, and a contract test rejects new ones."
  - "GIVEN a Commerce manifest that used the removed section WHEN validated against the release THEN the release notes name the generic replacement the extension adopts; the platform carries no compatibility shim."
subtasks:
  - subtask_ref: remove-extension-concepts
    title: "Delete Commerce-specific Core/Router concepts and add the platform-boundary contract test"
```
