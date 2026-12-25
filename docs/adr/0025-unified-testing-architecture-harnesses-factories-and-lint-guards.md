---
title: "ADR-0025: Unified Testing Architecture — Harnesses, Unit Factories, Extension Inheritance, and ACDD Lint Guards"
doc_type: adr
status: proposed
date: 2026-12-19
---

# ADR-0025: Unified Testing Architecture — Harnesses, Unit Factories, Extension Inheritance, and ACDD Lint Guards

## Status

Proposed. Delivery runs in this order:
[P-306](../milestones/P-306-inproc-legacy-test-migration-and-ratchet-burn-down.md) migrates the
suites onto the harnesses,
[P-305](../milestones/P-305-testing-sdk-and-acdd-lint-guards.md) packages the settled harnesses, and
[P-307](../milestones/P-307-unit-test-factories-builders-and-matrices.md) consolidates unit tests.

## Context

Post-`P-301`, ContextUnity has `RouterHarness` and `BrainHarness` under `tests/integration_inproc/`, but five structural gaps remain:

1. **Unmigrated in-proc ratchet**: 41 files remain in `LEGACY_UNMIGRATED_ALLOWLIST` inside [`tests/contracts/test_architecture_testing_boundaries.py`](../../tests/contracts/test_architecture_testing_boundaries.py).
2. **Cross-layer test imports**: 18 files in `services/{brain,router}/tests/` import root `tests/integration*` modules directly.
3. **Raw gRPC in unit tests**: 3 unit test files under `services/router/tests/unit/` call `grpc.aio.server` or `grpc.aio.insecure_channel` directly.
4. **No installable testing kit for extensions**: Because `tests/` is excluded from built wheels, external extensions (`contextunity-ext-commerce`, `contextunity-ext-kb`, `traverse-pim`) cannot import `ManifestBundleBuilder`, `RouterHarness`, or `BrainHarness`.
5. **Unit-test duplication**: Across 812 test files (~179k LOC), repeated inline payloads, local `_Fake*` classes, and copy-pasted scenarios accumulate in large unit suites.

## Decision

1. **Four-tier testing taxonomy**
   - `unit` (`services/*/tests/unit/`, `packages/*/tests/`): pure logic, protocol-faithful fakes, zero gRPC transport, zero imports from `tests/integration*`.
   - `contract` (`tests/contracts/`): static AST, boundary, schema invariants, and public surface proofs.
   - `integration_inproc` (`tests/integration_inproc/`): real servicers and permission interceptors on `127.0.0.1:0`, in-memory SQLite / `FakeAsyncRedis`, zero raw `grpc.aio` outside harness owners.
   - `integration_live` (`@pytest.mark.integration_live`, `tests/integration/`): real Postgres/Redis/Temporal parity lanes.

2. **Harness ownership rule (anti-YAGNI)**
   - Dedicated domain harnesses exist only where ≥5 in-proc suites share a transport boundary (`RouterHarness`, `BrainHarness`).
   - Other in-proc suites (`core`, `shield`, `forge`, `worker`) reuse `BrainHarness`/`RouterHarness`, the existing service fixtures, or one shared loopback context that serves caller-supplied servicers — never a bespoke service harness.
   - Harnesses own lifecycle, transport, token minting, and exception-safe nested `try/finally` teardown; test bodies own all assertions. Existing invariants `INV-TEST-INPROC-HARNESS`, `INV-TEST-HARNESS-ASSERTION-INTEGRITY`, `INV-TEST-CANONICAL-FIXTURES`, and `INV-TEST-DECOMPOSITION-DIET` remain canonically declared in [`docs/architecture/testing-standards.md`](../architecture/testing-standards.md).

3. **Unit test factories, payload builders, fakes, and matrices**
   - Canonical domain payload builders and protocol fakes live in `contextunity.core.testing` (cross-service) or `<pkg>/tests/` support modules (service-local, only when ≥2 test modules share them). Root integration suites may import service-local support; service suites never import root integration modules.
   - Homogeneous input/error/limit variations consolidate into `@pytest.mark.parametrize` matrices with immutable base state built once outside the loop.
   - Decompose test modules by **domain cohesion and duplication pain**, never by arbitrary LOC quotas (do not apply production 600–800 LOC rules to unit matrices).

4. **Extension inheritance via co-located `*.testing` subpackages**
   - `contextunity.core.testing` provides transport-free builders: `ManifestBundleBuilder`, `terminal_trace`, and `terminal_trace_with_artifact_user`. It has zero upward dependencies (`ARCH-CORE-LEAF`) and adds no Core dependency.
   - `contextunity.router.testing` provides `RouterHarness`, its role types, and `live_registration_store`. It requires the optional `testing` extra (`pytest`, `fakeredis`); the runtime dependency list excludes both, and an import without the extra fails with an error that names it.
   - `contextunity.brain.testing` provides `BrainHarness`, `BrainRole`, `InMemorySqliteBrainStore`, and `RecordingBoundaryInterceptor`.
   - Doubles that replace service internals stay in the monorepo `tests/` tree and out of the published interface.
   - `tests/integration_inproc/{router,brain}/harness.py` re-export the packaged classes, so each harness has one implementation.
   - External extensions consume these packages as development dependencies and never copy private `tests/` helpers.
   - Production modules outside `**/testing/**` never import `*.testing`.

5. **Guard ownership**
   - `.acdd/lint/zones.yaml` and `.acdd/lint/rules.yaml` own service-suite and production boundaries: `INV-TEST-UNIT-NO-INTEGRATION-IMPORT`, `INV-TEST-UNIT-NO-RAW-GRPC` (with `ARCH-TEST-UNIT-NO-RAW-GRPC-CHANNEL`), and `INV-TEST-EXTENSION-SDK-BOUNDARY`. Their `exclude_paths` are ratchets that `P-306` removes.
   - [`tests/contracts/test_architecture_testing_boundaries.py`](../../tests/contracts/test_architecture_testing_boundaries.py) is the single owner of `INV-TEST-INPROC-HARNESS`. It resolves import aliases and local rebinding, which `ast_pattern` rules do not, so no lint rule duplicates it.

## Consequences

- Extensions share the harness, bundle, and trace primitives of the core platform. The published harness interface becomes a compatibility surface released in lockstep.
- New cross-layer test imports, unit-level raw gRPC transport, and production imports of `*.testing` fail closed immediately under `acdd lint --categories arch,docs --severity error`.
- Legacy leaks stay explicitly enumerated in ratchets until burned down by `P-306` and unit duplication is consolidated by `P-307`.
