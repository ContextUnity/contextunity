---
title: "ContextUnity Testing Standards"
doc_type: architecture
---

# ContextUnity Testing Standards

This document establishes the canonical standards for writing, refactoring, and maintaining test suites within the ContextUnity monorepo.

**Local / production placement:** contracts must stay identical across backends. See [local-prod-parity.md](local-prod-parity.md) for the matrix (storage, Worker PATH L vs PATH T, Shield posture, object stores). Worker PATH L tests must not require a Temporal process; Huey simulate-success is not valid evidence.

**How to run tests:** [`TESTS.md`](../../TESTS.md)
defines focused widening and the full gate/lane map (**PATH L CLI local** vs
**prod-like Compose Postgres** vs unit/inproc vs Compose E2E). Do not document
manual `export BRAIN_TEST_DSN=…` as the primary path.

---

## 1. Assertion Standards

To prevent fragile test suites and reduce test maintenance overhead:
- **Assert Behavior**: Test what the system *does*, not what it *says*. Assert on side effects, returned structures, schema compliance, or specific exception classes raised.
- **Avoid Message Assertions**: Never assert on the exact string content of error messages or logs, unless verifying distinct error paths that raise the identical exception type. In such cases, use short keywords in the `match=` parameter.
- **Failures Fail Openly**: Avoid wrapping assertion assertions in try/except blocks; let exceptions bubble up naturally to provide clean tracebacks.

---

## 2. High-Fidelity Fakes over MagicMock

- **Minimize MagicMock**: Avoid generic `unittest.mock.MagicMock` or `pytest-mock` patches for complex components. MagicMock silently swallows typing mistakes and passes incorrect method invocations.
- **In-Memory Fakes**: Prefer fast, type-safe fakes that implement the current storage or client protocol, in-memory SQLite databases, or in-process local gRPC test servers.
- **Correctness**: Fakes must behave identically to real services under both success and failure states, verifying serialization and validation boundaries.

---

## 3. Test Deletion Policies

Regularly prune the test suite to keep execution times fast and code paths readable:
- **Always Delete**:
  - Pydantic echo tests (e.g., asserting that `frozen=True` or `extra="forbid"` raise validation errors, which is testing Pydantic itself).
  - Constructor default value audits (asserting default field values).
  - Import/export verification.
  - Standard library behavior echo tests.
- **Delete when Duplicate**:
  - Overlapping unit and integration tests checking the same behavior. Keep the one with the higher fidelity / behavior coverage.
- **Delete with Care**:
  - Asserting against static YAML structures or hardcoded prompt templates.

---

## 4. Mutation testing (pytest-gremlins)

- Mutation testing is a targeted confidence tool for high-risk policy,
  authentication, security, and branching logic; it is not an unconditional
  gate for every module.
- Required lanes remain those defined by [`TESTS.md`](../../TESTS.md).
- See [mutation-testing.md](../runbooks/mutation-testing.md) for the supported
  changed-code workflow and interpretation rules.

---

## 5. Production Seam Harnesses & Suite Diet

In-process integration tests (`tests/integration_inproc/`) prove real gRPC
transport, interceptor, serialization, and storage boundaries through cohesive
domain harnesses rather than inline server or channel boilerplate. See
[`TESTS.md`](../../TESTS.md) for marker semantics, owner lanes, and the
follow-up diet list.

> [!IMPORTANT]
> - INV-TEST-INPROC-HARNESS: In-process Router and Brain tests enter through [`RouterHarness`](../../tests/integration_inproc/router/harness.py) and [`BrainHarness`](../../tests/integration_inproc/brain/harness.py), enforced by [`test_inproc_tests_do_not_bypass_domain_harnesses`](../../tests/contracts/test_architecture_testing_boundaries.py).
> - INV-TEST-HARNESS-ASSERTION-INTEGRITY: Domain harnesses ([`RouterHarness`](../../tests/integration_inproc/router/harness.py), [`BrainHarness`](../../tests/integration_inproc/brain/harness.py)) own setup, transport lifecycle, and token minting, never scenario assertions; test functions retain full ownership of observable contract validations and status-code assertions.
> - INV-TEST-CANONICAL-FIXTURES: Shared registration bundles and execution traces are generated through [`ManifestBundleBuilder`](../../tests/integration_inproc/router/harness.py), [`terminal_trace`](../../tests/integration_inproc/trace_terminal_harness.py), and [`terminal_trace_with_artifact_user`](../../tests/integration_inproc/trace_terminal_harness.py) rather than ad-hoc inline dictionaries.
> - INV-TEST-DECOMPOSITION-DIET: New and migrated test files under `tests/integration_inproc/` stay under 350 lines with single-responsibility test functions under 40 lines, tracked in [`TESTS.md`](../../TESTS.md) and ratcheted by [`test_legacy_unmigrated_allowlist_has_no_stale_or_migrated_entries`](../../tests/contracts/test_architecture_testing_boundaries.py).

### Canonical Domain Harnesses & Fixture Builders

| Component | Coordinate | Responsibility |
| --- | --- | --- |
| [`RouterHarness`](../../tests/integration_inproc/router/harness.py) | `tests/integration_inproc/router/harness.py` | Boots real `DispatcherService` and `RouterPermissionInterceptor` on `127.0.0.1:0`, wires `redis_mode` (`"memory"`, `"live"`, or `"disabled"`), and exposes typed role token/client presets (`executor`, `admin`, `read_only`, `registrar`, `denied`). |
| [`ManifestBundleBuilder`](../../tests/integration_inproc/router/harness.py) | `tests/integration_inproc/router/harness.py` | Immutable fluent builder for valid Router registration bundles, automatic content hashes, and `ContextUnit` envelopes. |
| [`BrainHarness`](../../tests/integration_inproc/brain/harness.py) | `tests/integration_inproc/brain/harness.py` | Boots real `BrainService` and `BrainPermissionInterceptor` on `127.0.0.1:0` with tenant-scoped `BrainClient` presets and role tokens. |
| [`InMemorySqliteBrainStore`](../../tests/integration_inproc/brain/harness.py) | `tests/integration_inproc/brain/harness.py` | Zero-disk SQLite store backed by a unique shared-cache memory URI with deterministic anchor-connection teardown. |
| [`RecordingBoundaryInterceptor`](../../tests/integration_inproc/brain/harness.py) | `tests/integration_inproc/brain/harness.py` | Pass-through gRPC server interceptor recording invoked RPC method paths for public transport-boundary proofs. |
| [`terminal_trace`](../../tests/integration_inproc/trace_terminal_harness.py) | `tests/integration_inproc/trace_terminal_harness.py` | Canonical v1 terminal execution-trace wire factory (paired with [`terminal_trace_with_artifact_user`](../../tests/integration_inproc/trace_terminal_harness.py)). |

### Authoring Rules

- **No raw transport bypass**: Do not call `grpc.aio.server` or `grpc.aio.insecure_channel` directly in `tests/integration_inproc/` test modules. [`test_inproc_tests_do_not_bypass_domain_harnesses`](../../tests/contracts/test_architecture_testing_boundaries.py) fails closed on any unallowlisted raw gRPC construction, and [`test_legacy_unmigrated_allowlist_has_no_stale_or_migrated_entries`](../../tests/contracts/test_architecture_testing_boundaries.py) requires removing legacy allowlist entries as files migrate.
- **Helpers build state; tests assert**: Harnesses and `_support.py` builders return raw responses or let RPC errors propagate; status codes, payload fields, and non-mutation checks live directly in the test body.
- **Suite diet ceilings**: Keep new and migrated in-process test modules under 350 lines and each `def test_*` function under 40 lines; split multi-concern suites along domain seams (for example `tests/integration_inproc/router/engram/` and `tests/integration_inproc/retrieval/`).

---

## 6. Testing Layers & Service-Suite Boundaries

See [ADR-0025: Unified Testing Architecture — Harnesses, Unit Factories, Extension Inheritance, and ACDD Lint Guards](../adr/0025-unified-testing-architecture-harnesses-factories-and-lint-guards.md) (proposed) for the four-tier taxonomy (`unit`, `contract`, `integration_inproc`, `integration_live`) and planned delivery. The `exclude_paths` in `.acdd/lint/rules.yaml` list the files that do not yet meet the first two rules.

> [!IMPORTANT]
> - INV-TEST-UNIT-NO-INTEGRATION-IMPORT: Package and service unit tests (`services/*/tests/**`, `packages/*/tests/**`) never import root `tests/integration/**` or `tests/integration_inproc/**` modules; shared fixtures live in support modules of the owning service suite.
> - INV-TEST-UNIT-NO-RAW-GRPC: Unit tests (`services/*/tests/unit/**`, `packages/*/tests/**`) never construct `grpc.aio.server` or `grpc.aio.insecure_channel`; transport tests belong in `tests/integration_inproc/` behind domain harnesses.
> - INV-TEST-EXTENSION-SDK-BOUNDARY: Production code outside `**/testing/**` never imports `contextunity.*.testing` subpackages.
