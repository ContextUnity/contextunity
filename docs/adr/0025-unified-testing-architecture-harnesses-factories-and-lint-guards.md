---
title: "ADR-0025: Unified Testing Architecture — Harnesses, Unit Factories, Extension Inheritance, and ACDD Lint Guards"
doc_type: adr
status: accepted
date: 2026-12-19
---

# ADR-0025: Unified Testing Architecture — Harnesses, Unit Factories, Extension Inheritance, and ACDD Lint Guards

## Status

Accepted. In-process suites enter through domain harnesses, `contextunity.core.testing`
publishes Core testing helpers for platform and extension suites, and ACDD lint rules
enforce service-suite and testing-SDK boundaries.

## Context

In-process suites under `tests/integration_inproc/` enter through `RouterHarness`, `BrainHarness`, service fixtures, or a shared loopback context. Two structural gaps remain:

1. **No installable testing helpers for extensions**: Because `tests/` is excluded from built wheels, external extensions (`contextunity-ext-commerce`, `contextunity-ext-kb`, `traverse-pim`) cannot import `ManifestBundleBuilder`, terminal trace factories, or HMAC project-auth setup helpers without copying private `tests/` code or pulling platform server packages (`services/router`, `services/brain`) into extension dev dependencies.
2. **Unit-test duplication**: Across 812 test files (~179k LOC), repeated inline payloads, local `_Fake*` classes, and copy-pasted scenarios accumulate in large unit suites.

## Decision

1. **Four-tier testing taxonomy**
   - `unit` (`services/*/tests/unit/`, `packages/*/tests/`): pure logic, protocol-faithful fakes, zero gRPC transport, zero imports from `tests/integration*`.
   - `contract` (`tests/contracts/`): static AST, boundary, schema invariants, and public surface proofs.
   - `integration_inproc` (`tests/integration_inproc/`): real servicers and permission interceptors on `127.0.0.1:0`, in-memory SQLite / `FakeAsyncRedis`, zero raw `grpc.aio` outside harness owners.
   - `integration_live` (`@pytest.mark.integration_live`, `tests/integration/`): real Postgres/Redis/Temporal parity lanes.

2. **Harness ownership rule (anti-YAGNI)**
   - Dedicated domain harnesses exist only where ≥5 in-proc suites share a transport boundary (`RouterHarness`, `BrainHarness`).
   - Other in-proc suites (`core`, `shield`, `forge`, `worker`) reuse `BrainHarness`/`RouterHarness`, the existing service fixtures, or one shared loopback context that serves caller-supplied servicers — never a bespoke service harness.
   - Harnesses own lifecycle, transport, token minting, and exception-safe nested `try/finally` teardown; test bodies own all assertions. Existing invariants `INV-TEST-INPROC-HARNESS`, `INV-TEST-HARNESS-ASSERTION-INTEGRITY`, and `INV-TEST-CANONICAL-FIXTURES` remain canonically declared in [`docs/architecture/testing-standards.md`](../architecture/testing-standards.md).

3. **Unit test factories, payload builders, fakes, and matrices**
   - Cross-service payload builders live in `contextunity.core.testing`. Service-local builders and protocol fakes live in `<pkg>/tests/` support modules, only when ≥2 test modules share them. Root integration suites may import service-local support; service suites never import root integration modules.
   - Homogeneous input/error/limit variations consolidate into `@pytest.mark.parametrize` matrices with immutable base state built once outside the loop.
   - Decompose test modules by **domain cohesion and duplication pain**, never by arbitrary LOC quotas (do not apply production 600–800 LOC rules to unit matrices).

4. **Extension inheritance via `contextunity.core.testing` (Core-only boundary)**
   - External extensions connect only to ContextRouter through Core manifests and SDK contracts, never directly to Brain or Shield and never by importing platform service implementations (`services/router`, `services/brain`).
   - `contextunity.core.testing` is the sole published testing subpackage. It has zero upward dependencies (`ARCH-CORE-LEAF`), adds no new Core dependency, and contains no servers, fakes, or runtime rules of its own. It provides:
     - Transport-free builders: [`ManifestBundleBuilder`](../../packages/core/src/contextunity/core/testing/bundle.py), [`terminal_trace`](../../packages/core/src/contextunity/core/testing/traces.py), and [`terminal_trace_with_artifact_user`](../../packages/core/src/contextunity/core/testing/traces.py).
     - Project auth setup helpers: [`project_auth`](../../packages/core/src/contextunity/core/testing/auth.py) (context manager binding project identity and `HmacBackend` with exception-safe restoration) and [`mint_project_token`](../../packages/core/src/contextunity/core/testing/auth.py) (project-bound token minting through `TokenBuilder`).
   - Service-internal full harnesses (`RouterHarness` backed by `DispatcherService`, `BrainHarness` backed by `BrainService`) remain private under `tests/integration_inproc/` inside the platform monorepo so service internals never become an extension compatibility surface.
   - External extensions consume `contextunity.core.testing` from their existing `contextunity-core` dependency and never copy private `tests/` helpers or install platform services into dev dependencies.
   - Production modules outside `**/testing/**` never import `*.testing`.

5. **Guard ownership**
   - `.acdd/lint/zones.yaml` and `.acdd/lint/rules.yaml` own service-suite and production boundaries: `INV-TEST-UNIT-NO-INTEGRATION-IMPORT`, `INV-TEST-UNIT-NO-RAW-GRPC` (with `ARCH-TEST-UNIT-NO-RAW-GRPC-CHANNEL`), and `INV-TEST-EXTENSION-SDK-BOUNDARY`. The import and raw gRPC rules set `include_tests: true`, carry no exclusions, and have the detection limits listed in [testing standards](../architecture/testing-standards.md#lint-coverage-limits).
   - [`tests/contracts/test_architecture_testing_boundaries.py`](../../tests/contracts/test_architecture_testing_boundaries.py) is the single owner of `INV-TEST-INPROC-HARNESS`. It resolves import aliases and local rebinding, which `ast_pattern` rules do not, so no lint rule duplicates it.

## Consequences

- Extensions share the published bundle, trace, and project-auth setup helpers of the core platform. The published helper interface becomes a compatibility surface released in lockstep.
- Static cross-layer test imports, literal raw gRPC calls in service and package suites, and production imports of `*.testing` fail closed under `acdd lint --categories arch,docs --severity error`.
- Unit-test factory and matrix consolidation is distributed directly into the owning domain specs (`R-103`, `R-104`, `B-002`, `P-311`) rather than scheduled as a standalone cross-cutting test milestone.
