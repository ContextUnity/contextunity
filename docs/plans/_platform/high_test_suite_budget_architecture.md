# Test Suite Budget Architecture
**Initiative**: Platform Testing (`docs/plans/_platform`, root `tests/`, package/service test suites)
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal
ContextUnity currently has a useful but uneven test layout:

- Root platform tests under `tests/` already distinguish `contract`, `inproc`, and `integration_live` intent.
- Package and service tests live beside their owners under `packages/*/tests/` and `services/*/tests/`.
- Optional extensions such as Commerce and RAG keep separate test trees and are excluded from the default root gate when they are outside the workspace.
- CI and `scripts/hooks/pre-push` still run large path-based suites, which makes the fast signal depend more on directory shape than on test value.

The goal is to introduce an explicit **test budget** for the always-run platform suite:

> Core / Golden test suite: at most 100 high-value logical tests. A new core test is accepted only when it is more valuable than the weakest current core test, or when a weaker test is merged, demoted, or removed without losing regression intent.

This is not a cap on all tests. It is a cap on the tests that run in every default gate.

**Rationale & Impact (MANDATORY)**: ContextUnity is a service mesh; slow or noisy gates encourage agents and humans to skip verification. A small core suite keeps the most important contracts permanently visible: ContextToken, ContextUnit, gRPC metadata, manifest compilation, cross-service in-process RPC, permission interceptors, and platform boundary guards. Regression tests remain preserved, but they move into explicit archive or extended jobs instead of bloating the always-run loop.

## 2. Boundaries & Invariants
- Do not delete regression coverage just to satisfy the core budget. Preserve the original bug intent in `regression` unless the test is demonstrably duplicate, impossible, or obsolete.
- Do not move tests across ownership boundaries unless the test asserts a cross-package platform invariant. Local implementation tests should stay under the package or service that owns the code.
- Do not require live Postgres, Redis, Docker, Temporal, external APIs, or real service daemons in `core`.
- Do not weaken existing security guarantees around ContextToken, service permission interceptors, tenant isolation, mTLS/PKI posture, or no-direct-env guards.
- Preserve the existing `contract`, `inproc`, `integration`, and `integration_live` markers during migration. Add budget markers beside them; do not replace semantic markers in one pass.
- Keep `extensions/commerce`, `extensions/rag`, and `extensions/spatial` out of the default root workspace gate unless their workspace membership changes.
- Any `.proto` test migration that touches `packages/core/protos/` must still run `uv run scripts/build_protos.py`.

## 3. Target Test Taxonomy

### 3.1 Core / Golden (`@pytest.mark.core`)
Budget: **maximum 100 logical tests**.

Purpose: fast, deterministic, always-run tests that protect the platform contract. These are the tests a developer or agent should run before trusting any cross-cutting change.

Allowed content:
- Token signing, verification, permission scope, and metadata propagation.
- `ContextUnit` invariants and protobuf compatibility.
- Manifest schema and SDK bootstrap smoke tests.
- gRPC interceptor and in-process service round-trip smoke tests.
- Static architectural guards that prevent known platform boundary violations.
- One representative happy path per critical service boundary.

Disallowed content:
- Implementation detail assertions for one helper function.
- Repeated variants of the same validation rule.
- Slow storage semantics, live infrastructure, or network-dependent tests.
- Bug-specific regression cases that do not generalize into an invariant.

Recommended layout:

```text
tests/core/
  test_contextunit_contract.py
  test_contexttoken_contract.py
  test_sdk_metadata_contract.py
  test_manifest_contract.py
  test_service_mesh_contract.py
  test_architecture_guards.py
  inproc/
    test_router_roundtrip.py
    test_shield_roundtrip.py
    test_worker_roundtrip.py
    test_cross_service_roundtrip.py
```

Migration note: this can be introduced with markers first, then file moves later. The first phase should avoid unnecessary churn.

### 3.2 Regression Archive (`@pytest.mark.regression`)
Budget: no hard cap. Curated by usefulness.

Purpose: preserve tests for bugs that already happened or high-risk edge cases that are too specific for core.

Recommended layout:

```text
tests/regression/
  router/
  brain/
  shield/
  zero/
  worker/
  core/
```

Each regression file should include a short module docstring or test name that states the original failure mode. A regression test may be promoted to `core` only when it protects a broad invariant, not just a historical incident.

### 3.3 Component Suites (`packages/*/tests`, `services/*/tests`)
Budget: owned by the component, not by the platform core limit.

Purpose: validate local behavior close to the code owner. These suites can contain ordinary unit tests, service-specific contract tests, model tests, and implementation-level tests when they are genuinely useful.

Rules:
- Component tests should use `@pytest.mark.component` unless they already carry a stronger semantic marker.
- A component test can also be marked `core` only if it protects a platform-wide invariant.
- Component suites should remain runnable directly, e.g. `uv run pytest services/router/tests/`.

### 3.4 Extended / In-Process Integration (`@pytest.mark.extended` + optional `@pytest.mark.inproc`)
Budget: no hard cap, but each test must justify cross-component setup cost.

Purpose: richer integration paths that are deterministic but heavier than core. Existing `tests/integration_inproc/` should mostly live here, with only the best representative smoke tests marked `core`.

Recommended command:

```bash
uv run --all-packages pytest -m "extended or inproc" -v --tb=short
```

### 3.5 Live Infrastructure (`@pytest.mark.integration_live`)
Budget: no hard cap. Not default.

Purpose: storage and infrastructure semantics that cannot be represented by in-process fakes: pgvector, Redis revocation, external service behavior, and deployment-like paths.

Recommended command:

```bash
uv run --all-packages pytest -m integration_live -v --tb=short
```

## 4. Pytest Configuration
Update root `pyproject.toml` markers:

```toml
[tool.pytest.ini_options]
markers = [
    "core: always-run golden platform suite; hard budget of <=100 logical tests",
    "component: package/service-owned tests outside the platform core budget",
    "regression: archived bug-specific tests; not part of default core gate",
    "extended: deterministic but heavier integration or behavioral coverage",
    "contract: fast deterministic contract / smoke tests (no real service TCP)",
    "inproc: strict in-process gRPC (real servicer + interceptor + SDK on localhost:0)",
    "integration: optional cross-process or legacy integration (prefer contract/inproc)",
    "integration_live: requires Postgres, Redis, or other real infra -- not a default CI gate",
]
```

Recommended commands:

```bash
# Fast default gate.
uv run --all-packages pytest -m core --strict-markers -q --tb=short

# Component suite for a touched package or service.
uv run pytest services/router/tests/ -v --tb=short

# Regression archive.
uv run --all-packages pytest -m regression -v --tb=short

# Full deterministic suite, still no live infra.
uv run --all-packages pytest -m "core or component or regression or extended or contract or inproc" -v --tb=short

# Live infrastructure only.
uv run --all-packages pytest -m integration_live -v --tb=short
```

## 5. Core Budget Enforcement
Add a lightweight budget check after the first marker pass:

```bash
uv run pytest --collect-only -q -m core | python scripts/test_budget.py --max-core-tests 100
```

The script should count collected test items, not files. It should fail when the budget is exceeded and print the current count.

Acceptance rules for adding `@pytest.mark.core`:
- The test protects a public platform contract or a critical cross-service invariant.
- The test is deterministic and does not use live infrastructure.
- The test runs quickly enough to belong in every local and CI gate.
- The author can name the weaker core test it replaces, merges with, or demotes if the suite is already at budget.

Demotion rules:
- Demote to `regression` when the test protects a historical bug but not a broad invariant.
- Demote to `component` when the test belongs to one service implementation.
- Demote to `extended` when the test is deterministic but too broad or setup-heavy for the default loop.
- Delete only when the test is duplicate, flaky without useful signal, obsolete, or asserts irrelevant implementation details.

## 6. Migration Plan for Current Tests

Current rough inventory: 156 test files under root `tests/`, `packages/`, `services/`, and selected `extensions/` when excluding virtualenv and cache directories. The migration should be marker-first, then directory cleanup.

### Phase 1: Inventory and Classify
- [ ] Generate a machine-readable inventory of collected test items with path, marker, duration, and failure history where available.
- [ ] Add missing semantic markers without moving files.
- [ ] Mark the first core candidate set. Start under budget; do not aim for exactly 100.
- [ ] Tag obvious bug-history tests as `regression`.
- [ ] Tag ordinary package/service tests as `component`.
- [ ] Tag heavier deterministic cross-service paths as `extended`.

Suggested first core candidates:
- `tests/contracts/test_sdk_metadata_smoke.py`
- `tests/test_architecture_conformance.py`
- `tests/test_service_mesh_auth.py`
- `tests/test_token_compliance.py`
- Representative tests from `tests/integration_inproc/`, not every variant.
- Core manifest, protobuf, token, SDK, and security smoke tests from `packages/core/tests/`.
- One interceptor or service contract smoke per service where it protects platform behavior.

### Phase 2: Configure Gates
- [ ] Register `core`, `component`, `regression`, and `extended` markers in root `pyproject.toml`.
- [ ] Add `scripts/test_budget.py`.
- [ ] Update `scripts/hooks/pre-push` to run the core budget gate first.
- [ ] Keep the existing full deterministic suite as a second phase while migration is in progress.
- [ ] Add a CI job named `core-golden` that runs on every platform code change.
- [ ] Add a CI job named `regression-archive` that runs on PRs touching test-covered domains, or at least nightly/pre-release.
- [ ] Keep live infrastructure jobs separate and explicitly marked.

### Phase 3: Reshape Root Tests
- [ ] Create `tests/core/` and move only platform-owned golden tests there.
- [ ] Create `tests/regression/` for root-owned historical bug tests.
- [ ] Keep `tests/integration_inproc/` for heavier in-process suites, or move them under `tests/extended/inproc/` after imports stabilize.
- [ ] Update `tests/README.md`, `tests/contracts/README.md`, `tests/integration_inproc/README.md`, and `tests/LIVE_INFRA.md`.
- [ ] Grep docs and hooks for stale path assumptions after moves.

### Phase 4: Component Ownership Cleanup
- [ ] For `packages/core/tests/`, promote only broad Core protocol tests to `core`; keep local model/helper tests as `component`.
- [ ] For `services/router/tests/`, keep graph compiler and platform tool implementation tests as `component`; promote only manifest registration, execution contract, and permission-path smokes when they protect platform invariants.
- [ ] For `services/brain/tests/`, keep pgvector/Postgres behavior out of `core`; use `integration_live` for storage semantics.
- [ ] For `services/shield/tests/`, split pure token/PKI/interceptor invariants from Redis-backed revocation or policy-store paths.
- [ ] For `services/zero`, `worker`, `view`, and `workshop`, promote only representative service-boundary smokes if they are fast and deterministic.
- [ ] Leave optional non-workspace suites (`extensions/commerce`, `extensions/rag`, `extensions/spatial`) under their package-local commands unless their workspace status changes.

### Phase 5: Enforce the Budget Culture
- [ ] Add a short "Adding a Core Test" checklist to `tests/README.md`.
- [ ] Require PRs that add `@pytest.mark.core` to state the invariant protected and the test displaced, merged, or demoted when at budget.
- [ ] Periodically review the slowest and weakest core tests.
- [ ] Track core count and runtime in CI output.
- [ ] Treat flaky core tests as release blockers: fix, demote, or delete with rationale.

## 7. Proposed CI Shape

```text
lint
core-golden
  uv run --all-packages pytest -m core --strict-markers -q --tb=short
  uv run pytest --collect-only -q -m core | python scripts/test_budget.py --max-core-tests 100

changed-component-tests
  packages/core/tests/ when packages/core changes
  services/router/tests/ when router or core changes
  service-local suites for touched services

regression-archive
  uv run --all-packages pytest -m regression -v --tb=short

extended-inproc
  uv run --all-packages pytest -m "extended or inproc" -v --tb=short

live-infra
  explicit/manual/nightly/pre-release only
```

During migration, keep the existing full monorepo test matrix as a safety net. Remove or narrow it only after the marker taxonomy is stable and the core gate has caught real regressions for several cycles.

## 8. User Review Required
> [!IMPORTANT]
> This plan changes test governance, CI expectations, and pre-push behavior. The risky part is not adding markers; it is later demoting or deleting tests. No test should be removed solely to satisfy the number 100. The required review question for implementation is: which current tests deserve to be in the first `core` candidate set, and which should become `regression` instead of disappearing?
