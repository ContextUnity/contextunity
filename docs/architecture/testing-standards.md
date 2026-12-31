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
- **Failures Fail Openly**: Avoid wrapping assertions in try/except blocks; let exceptions bubble up naturally to provide clean tracebacks.
- **No wall-clock upper bounds**: Unit and in-process tests prove deadlines and limits structurally (the deadline error is raised while the blocker still holds, concurrency maxima stay within limits). Latency budgets belong in explicit `slow` benchmarks (`ARCH-TEST-NO-WALL-CLOCK-UPPER-BOUND`). A generous liveness timeout that only stops a hang is allowed.
- **No process-state leaks**: Each test leaves process globals as it found them. An autouse fixture in [`tests/integration_inproc/conftest.py`](../../tests/integration_inproc/conftest.py) restores `graph_registry` and closes cached Router `BrainClient` entries.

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
- Required lanes remain those defined by [`TESTS.md`](../../TESTS.md). The
  `router` owner of `scripts/test_gate.py` runs the ordinary Router suite and
  then the local in-process Router suites, excluding `integration_live` and `slow`.
  The TOON evaluation suite needs its locked Node dependencies:
  `npm --prefix services/router/tests/toon_reference ci`.
- Security guards need a mutation proof: the covering test fails when the guard
  is broken, as described in [`TESTS.md`](../../TESTS.md#mutation-proof-build-self-check--review-gate).
- See [mutation-testing.md](../runbooks/mutation-testing.md) for the supported
  changed-code workflow and interpretation rules.

---

## 5. Production Seam Harnesses & Suite Cohesion

In-process integration tests (`tests/integration_inproc/`) prove real gRPC
transport, interceptor, serialization, and storage boundaries through cohesive
domain harnesses rather than inline server or channel boilerplate. See
[`TESTS.md`](../../TESTS.md) for marker semantics and owner lanes.

> [!IMPORTANT]
> - INV-TEST-INPROC-HARNESS: In-process Router and Brain tests enter through [`RouterHarness`](../../tests/integration_inproc/router/harness.py) and [`BrainHarness`](../../tests/integration_inproc/brain/harness.py), enforced by [`test_inproc_tests_do_not_bypass_domain_harnesses`](../../tests/contracts/test_architecture_testing_boundaries.py).
> - INV-TEST-HARNESS-ASSERTION-INTEGRITY: Domain harnesses ([`RouterHarness`](../../tests/integration_inproc/router/harness.py), [`BrainHarness`](../../tests/integration_inproc/brain/harness.py)) own setup, transport lifecycle, and token minting, never scenario assertions; test functions retain full ownership of observable contract validations and status-code assertions.
> - INV-TEST-CANONICAL-FIXTURES: Shared registration bundles and execution traces are generated through [`ManifestBundleBuilder`](../../packages/core/src/contextunity/core/testing/bundle.py), [`terminal_trace`](../../packages/core/src/contextunity/core/testing/traces.py), and [`terminal_trace_with_artifact_user`](../../packages/core/src/contextunity/core/testing/traces.py) rather than ad-hoc inline dictionaries.

### Canonical Domain Harnesses & Fixture Builders

| Component | Coordinate | Responsibility |
| --- | --- | --- |
| [`RouterHarness`](../../tests/integration_inproc/router/harness.py) | `tests/integration_inproc/router/harness.py` | Boots real `DispatcherService` and `RouterPermissionInterceptor` on `127.0.0.1:0`, wires `redis_mode` (`"memory"`, `"live"`, or `"disabled"`), and exposes typed role token/client presets (`executor`, `admin`, `read_only`, `registrar`, `denied`). |
| [`ManifestBundleBuilder`](../../packages/core/src/contextunity/core/testing/bundle.py) | `packages/core/src/contextunity/core/testing/bundle.py` | Immutable fluent builder for valid Router registration bundles with automatic content hashes. |
| [`BrainHarness`](../../tests/integration_inproc/brain/harness.py) | `tests/integration_inproc/brain/harness.py` | Boots real `BrainService` and `BrainPermissionInterceptor` on `127.0.0.1:0` with tenant-scoped `BrainClient` presets and role tokens. |
| [`InMemorySqliteBrainStore`](../../tests/integration_inproc/brain/harness.py) | `tests/integration_inproc/brain/harness.py` | Zero-disk SQLite store backed by a unique shared-cache memory URI with deterministic anchor-connection teardown. |
| [`RecordingBoundaryInterceptor`](../../tests/integration_inproc/brain/harness.py) | `tests/integration_inproc/brain/harness.py` | Pass-through gRPC server interceptor recording invoked RPC method paths for public transport-boundary proofs. |
| [`terminal_trace`](../../packages/core/src/contextunity/core/testing/traces.py) | `packages/core/src/contextunity/core/testing/traces.py` | Canonical v1 terminal execution-trace wire factory (paired with [`terminal_trace_with_artifact_user`](../../packages/core/src/contextunity/core/testing/traces.py)). |
| [`project_auth`](../../packages/core/src/contextunity/core/testing/auth.py) | `packages/core/src/contextunity/core/testing/auth.py` | Context manager binding project identity and `HmacBackend` with exception-safe restoration on exit. |
| [`mint_project_token`](../../packages/core/src/contextunity/core/testing/auth.py) | `packages/core/src/contextunity/core/testing/auth.py` | Mints a project-bound `ContextToken` through `TokenBuilder`. |

### Published Extension Helpers (`contextunity.core.testing`)

Platform and extension test suites import shared Core setup helpers from
`contextunity.core.testing`:
[`ManifestBundleBuilder`](../../packages/core/src/contextunity/core/testing/bundle.py),
[`terminal_trace`](../../packages/core/src/contextunity/core/testing/traces.py),
[`terminal_trace_with_artifact_user`](../../packages/core/src/contextunity/core/testing/traces.py),
[`project_auth`](../../packages/core/src/contextunity/core/testing/auth.py), and
[`mint_project_token`](../../packages/core/src/contextunity/core/testing/auth.py).
The subpackage ships inside `contextunity-core` with no service dependencies, servers, or fakes.

```python
from contextunity.core.testing import (
    ManifestBundleBuilder,
    mint_project_token,
    project_auth,
    terminal_trace,
    terminal_trace_with_artifact_user,
)

bundle = ManifestBundleBuilder().with_project("ext-proj").build()
trace = terminal_trace(tenant_id="tenant-1", user_id="user-1", status="succeeded")
artifact_trace = terminal_trace_with_artifact_user(
    tenant_id="tenant-1", trace_user_id="user-1", artifact_user_id="user-2"
)
with project_auth(project_id="ext-proj", secret="test-secret") as tokens:
    token = mint_project_token(permissions=("tools:execute",), builder=tokens)
```

### Authoring Rules

- **No raw transport bypass**: Do not call `grpc.aio.server` or `grpc.aio.insecure_channel` in `tests/integration_inproc/` outside the `HARNESS_OWNER_PATHS` modules. [`test_inproc_tests_do_not_bypass_domain_harnesses`](../../tests/contracts/test_architecture_testing_boundaries.py) resolves import aliases and local rebinding, names the file and line of each call, and fails when an owner path does not exist.
- **Helpers build state; tests assert**: Harnesses and `_support.py` builders return raw responses or let RPC errors propagate; status codes, payload fields, and non-mutation checks live directly in the test body.
- **Cohesion over size**: Split a long module or test when it covers different topics (for example `tests/integration_inproc/router/engram/` and `tests/integration_inproc/retrieval/`); keep one scenario in one test. About 350 lines per module and 40 lines per test is a prompt to look for a seam, not a limit: review judges cohesion, and no check measures size. Move setup into helpers before splitting a scenario, and keep every state check that followed each step.

---

## 6. Testing Layers & Service-Suite Boundaries

See [ADR-0025: Unified Testing Architecture — Harnesses, Unit Factories, Extension Inheritance, and ACDD Lint Guards](../adr/0025-unified-testing-architecture-harnesses-factories-and-lint-guards.md) for the four-tier taxonomy (`unit`, `contract`, `integration_inproc`, `integration_live`). All three rules live in `.acdd/lint/rules.yaml`: the first two cover `services/*/tests/**` and `packages/*/tests/**` with `include_tests: true` and no exclusions, and `INV-TEST-EXTENSION-SDK-BOUNDARY` covers production zones outside `**/testing/**`.

> [!IMPORTANT]
> - INV-TEST-UNIT-NO-INTEGRATION-IMPORT: Package and service suites (`services/*/tests/**`, `packages/*/tests/**`) never import root `tests/integration/**` or `tests/integration_inproc/**` modules; shared fixtures live in support modules of the owning service suite.
> - INV-TEST-UNIT-NO-RAW-GRPC: Service and package suites (`services/*/tests/**`, `packages/*/tests/**`) never construct `grpc.aio.server` or `grpc.aio.insecure_channel`; transport tests belong in `tests/integration_inproc/` behind domain harnesses.
> - INV-TEST-EXTENSION-SDK-BOUNDARY: Production code outside `**/testing/**` never imports `contextunity.*.testing` subpackages.

### Lint Coverage Limits

The lint rules do not detect the following; review covers it:

- The import rules (`INV-TEST-UNIT-NO-INTEGRATION-IMPORT` and `INV-TEST-EXTENSION-SDK-BOUNDARY`) check static `import` edges. They do not see `importlib.import_module` strings, `pytest_plugins` strings, or targets the index cannot resolve.
- The raw gRPC rules match the literal calls `grpc.aio.server(...)` and `grpc.aio.insecure_channel(...)`. They do not match module or name aliases, bare imported names, or a stored reference called later. Alias resolution applies only to `tests/integration_inproc/`.
