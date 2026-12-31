# ContextUnity Tests

This file is the canonical source for test placement, markers, invocation, and
gate routing. Test-specific `AGENTS.md` files may add owner-local invariants,
but must not redefine the repository taxonomy or gate commands.

## Default Workflow

Run tests from the repository root. Start with the smallest target that can
fail the changed behavior, then widen only to the lanes required by the
boundary.

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest <nodeid-or-path> -q --tb=line
```

- Prefer nodeid, then file, then owner directory.
- Use `-q --tb=line`; do not start with `-v`, `-vv`, or `-s`.
- Pytest ignores local `.env` files by default. A lane that intentionally uses operator configuration sets `CU_TEST_ALLOW_DOTENV=1`.
- On failure, rerun the same target once with `--lf -q --tb=short`.
- Use `--strict-markers` for owner and integration lanes.
- A required lane that skips is not green.
- Run `python3 scripts/test_gate.py pre-push` for the final ordinary gate.
- Run full owner suites, the final ordinary gate, and named heavy or live gates
  in a background command with an adequate timeout, wait for completion, and
  record the final exit code. Truncated or partial output is not a result.
- For a lane expected to exceed one hour, use a durable runner that retains
  the log and exit status; inspect both before reporting completion.

## Test Taxonomy

| Location | Owner and boundary | Required markers |
| --- | --- | --- |
| `packages/core/tests/` | Core unit, parser, pricing, SDK, manifest, and deterministic component behavior | `unit` where applicable |
| `packages/cli/tests/` | CLI parsing, commands, local composition, and deterministic process adapters | owner convention |
| `packages/django/tests/` | Django SDK client, middleware, and typing integration | owner convention |
| `services/<service>/tests/` | Service-owned unit and deterministic component behavior | owner convention |
| `services/forge/tests/dashboard/` | Dashboard and Brain-data projections | owner convention |
| `tests/contracts/` | Alias/dataflow guards, schema/metadata/wheel contracts, and gate contracts (structural/dependency bans live in `.acdd/lint/rules.yaml`) | `contract` |
| `tests/integration_inproc/` | Real `grpc.aio` localhost servers, production servicers/interceptors, generated clients, and SDK round-trips | `integration`, `inproc` |
| `tests/integration/cli/` | Real CLI processes and service lifecycle | `integration` |
| `tests/integration/brain/postgres/` | Brain PostgreSQL, RLS, migrations, concurrency, restart, and durable parity | `integration`, `integration_live` |
| `tests/integration/router/` and root Router integration modules | Redis persistence, registration, and process-backed Router behavior | `integration`; add `integration_live` for external state and `slow` for explicit operator/provider evaluations |
| `tests/integration/shield/` | Shield subprocess or external-state behavior | `integration`; add `integration_live` for external state |
| `tests/integration/worker/` | Worker process, Temporal, Docker, or runtime behavior | `integration`; add `integration_live` for external state |
| `tests/tooling/` | Repository test tooling and split-parity utilities | `contract` where static-only |
| `services/brain/benchmarks/` | Explicit performance contracts | `slow` or owner marker |

Keep a test with the narrowest production owner. Do not move a test into an
integration directory merely because it has several collaborators. Split mixed
unit/transport/live modules at the behavioral seam before moving them.

## Marker Semantics

| Marker | Meaning | Ordinary pre-push |
| --- | --- | --- |
| `unit` | Fast isolated behavior | included |
| `contract` | Fast deterministic static/runtime contract without real service TCP | included |
| `ordinary` | Hermetic ordinary test | included |
| `integration`, `inproc` | Real in-process transport | excluded; run explicitly |
| `integration` | Cross-process or external integration | excluded; run explicitly |
| `integration_live` | Real PostgreSQL, Redis, Temporal, Docker, or external state | excluded; named gate only |
| `slow` | Timing/performance contract or explicit operator/provider evaluation | excluded; run explicitly |
| `e2e` | Full user/system flow | explicit only |
| `flaky` | Quarantined instability requiring investigation | never evidence of completion |

## Evidence Ladder

| Lane | Use when behavior depends on | Required proof |
| --- | --- | --- |
| Focused | One changed seam | Success, rejection, gate-off, and regression behavior |
| Owner component | Shared owner fixtures, storage, config, or composition | Owner suite without external infrastructure |
| In-process transport | Serialization, generated clients, interceptors, auth, or RPC wiring | Real localhost server and public client |
| Process integration | CLI, subprocess, filesystem lifecycle, or multi-process behavior | Real production entrypoint and cleanup |
| Live resource | PostgreSQL, Redis, Temporal, migrations, RLS, transactions, restart, or backend parity | Named fail-closed resource gate |
| Release | Stable intended diff | Outer pre-push-mode gate exit code plus any required named lanes |

SQLite or fake-backed success is not PostgreSQL/Redis/Temporal parity. A
metadata-only test is not transport proof.

## Ordinary And Staged Gates

`scripts/test_gate.py pre-push` runs every lightweight owner (`core`, `cli`, `django`, `brain`, `forge`, `router`, `shield`, `worker`, `root`) serially excluding `integration`, `integration_live`, and `slow`, then runs ACDD workspace gates (`acdd build`, `acdd validate`, `acdd docs check`, `acdd lint --categories all --severity error`, `acdd lint eval`) when `acdd` is installed (fail-closed when `CU_REQUIRE_ACDD=1`). Resource paths launch Docker only when `CU_REQUIRE_LIVE=1`; ordinary push remains infrastructure-free. A manual clean-worktree invocation runs the all-lightweight baseline.

## Test Authoring And Architecture Guards

Load `test-suite-rules` before authoring, modifying, or refactoring tests:
- Assert observable behavior through real production callers and stores; isolate only external boundaries and clean up temporary resources (`BEFORE == AFTER`).
- Enter in-process Router and Brain transport tests through [`RouterHarness`](tests/integration_inproc/router/harness.py) (re-exporting `ManifestBundleBuilder`) and [`BrainHarness`](tests/integration_inproc/brain/harness.py) (with [`InMemorySqliteBrainStore`](tests/integration_inproc/brain/harness.py) and [`RecordingBoundaryInterceptor`](tests/integration_inproc/brain/harness.py)), documented in [`docs/architecture/testing-standards.md`](docs/architecture/testing-standards.md). Serve handlers or interceptors that no domain harness owns through [`serve_loopback` and `open_channel`](tests/integration_inproc/loopback.py). Direct or aliased `grpc.aio.server` and `grpc.aio.insecure_channel` calls in `tests/integration_inproc/` outside the harness owners are rejected by [`test_inproc_tests_do_not_bypass_domain_harnesses`](tests/contracts/test_architecture_testing_boundaries.py).
- Import shared Core test setup helpers from `contextunity.core.testing`: [`ManifestBundleBuilder`](packages/core/src/contextunity/core/testing/bundle.py), [`terminal_trace`](packages/core/src/contextunity/core/testing/traces.py), [`terminal_trace_with_artifact_user`](packages/core/src/contextunity/core/testing/traces.py), [`project_auth`](packages/core/src/contextunity/core/testing/auth.py), and [`mint_project_token`](packages/core/src/contextunity/core/testing/auth.py):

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
- Put static dependency, cycle, single-owner, and AST pattern boundaries in `.acdd/lint/rules.yaml` + `.acdd/lint/zones.yaml` (or inline `` ```acdd-rule `` blocks in `docs/architecture/*.md`), not Python regex/grep test scripts.
- Service and package suites import nothing from `tests/integration*` and construct no raw `grpc.aio` server or channel. The lint rules have [detection limits](docs/architecture/testing-standards.md#lint-coverage-limits).
- Reserve `tests/contracts/` and owner unit guards strictly for checks requiring Python AST dataflow/alias tracking, call cardinality, Pydantic/manifest introspection, lockfiles, deployment YAML, or runtime imports.

### Test Module Size

Split a long test module or function when it covers different topics, not to
reach a line count. See the authoring rules in
[`docs/architecture/testing-standards.md`](docs/architecture/testing-standards.md).

Pre-commit uses `scripts/test_gate.py staged`: it runs lint, staged-owner
lightweight tests, and type checking for every staged Python file.
Pulumi files use their own project environment and BasedPyright configuration.
Unknown or
shared staged paths and malformed or unavailable ordinary push ranges fall back
to all lightweight owners. Required-live pre-push fails on an unavailable range.

Canonical entrypoints:

```bash
python3 scripts/test_gate.py ordinary
python3 scripts/test_gate.py pre-push
CU_REQUIRE_LIVE=1 python3 scripts/test_gate.py pre-push
python3 scripts/test_gate.py ordinary --keep-going
```

## Owner Commands

These commands are complete owner-verification suites and may be broader than
the canonical ordinary marker expression. Use `test_gate.py ordinary` or the
Git hooks when the lightweight ordinary boundary is required.

```bash
# Core
UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest packages/core/tests -q --tb=line --strict-markers

# CLI
UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest packages/cli/tests -q --tb=line --strict-markers

# Django
UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest packages/django/tests -q --tb=line --strict-markers

# Brain, without a live DSN
BRAIN_TEST_DSN= UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest services/brain/tests -m 'not integration_live' -q --tb=line --strict-markers

# Forge lightweight only
BRAIN_TEST_DSN= UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest services/forge/tests \
  -m 'not integration and not integration_live and not slow' \
  -q --tb=line --strict-markers

# Router lightweight only
UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest services/router/tests \
  --ignore=services/router/tests/integration \
  -m 'not integration and not integration_live and not slow' -q --tb=line --strict-markers --timeout=60

# Shield and Worker
UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest services/shield/tests \
  -m 'not slow' -q --tb=line --strict-markers
UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest services/worker/tests -q --tb=line --strict-markers

# Root in-process transport
UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest tests/integration_inproc \
  -m 'integration and inproc' -q --tb=line --strict-markers

# Root process integration without live resources
UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest tests/integration \
  -m 'integration and not integration_live' -q --tb=line --strict-markers

# Root contract, architecture, and tooling guards
UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest tests \
  --ignore=tests/integration --ignore=tests/integration_inproc \
  -m 'not integration and not integration_live and not slow' -q --tb=line --strict-markers

# ACDD workspace validation, architectural/docs/syntax lint, and rule eval
acdd build && acdd validate && acdd docs check && acdd lint --categories all --severity error && acdd lint eval
```

Extension repositories (`contextunity-ext-commerce`, `contextunity-ext-kb`) own their own `TESTS.md` and CI lanes in their respective Git repositories. Package-specific `AGENTS.md` files own only narrower fixtures and invariants.

## Named Heavy And Live Gates

| Boundary | Command | Automatic pre-push selection |
| --- | --- | --- |
| Brain PostgreSQL/RLS/migrations | `python3 scripts/test_gate.py live brain` | matching paths only with `CU_REQUIRE_LIVE=1` |
| Router Redis | `python3 scripts/test_gate.py live router` | matching paths only with `CU_REQUIRE_LIVE=1`; required selection is `integration_live and not slow` |
| Worker live runtime | `CU_COMPOSE_E2E=1 CU_PLATFORM_SECRET=... python3 scripts/test_gate.py live worker` | explicit only |
| Worker Temporal | owner Temporal integration lane | explicit only |
| CLI process | `tests/integration/cli/` | explicit only |

With `CU_REQUIRE_LIVE=1`, pre-push provisions only resources matched by the
changed paths.

The Brain gate uses `BRAIN_TEST_DSN` or its owned host/network-aware setup. Required gates fail when infrastructure is absent or when required tests skip.

Optional Router provider/evaluation modules carry `integration`,
`integration_live`, and `slow`. They are excluded from the required Redis lane,
so they are deselected when operator credentials are absent. Run
them only with their explicit opt-in requirements:

```bash
TOON_EVAL_LIVE=1 TOON_EVAL_MODEL=openai/gpt-5.6-luna CU_TEST_ALLOW_DOTENV=1 \
  UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest \
  tests/integration/router/test_toon_evaluation_live.py \
  -m 'integration_live and slow' -q --tb=line --strict-markers

CU_COMPOSE_E2E=1 CU_CP3_REAL_LLM=1 CU_PLATFORM_SECRET="$CU_PLATFORM_SECRET" \
  UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest \
  tests/integration/router/test_live_router_auto_extract.py \
  -m 'integration_live and slow' -q --tb=line --strict-markers

CU_ENGRAM_REAL_LLM=1 CU_TEST_ALLOW_DOTENV=1 \
  CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_ENABLED=1 \
  UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest \
  tests/integration/router/test_engram_consolidation_live.py \
  -m 'integration_live and slow' -q --tb=line --strict-markers
```

## Live Infrastructure Rules

- Ordinary pytest must not probe, discover, or synthesize live endpoints.
- `POSTGRES_DSN` is a Brain runtime setting, not a test selector.
- Brain live tests use `--brain-test-dsn` or `BRAIN_TEST_DSN`.
- Root pytest defaults `REDIS_ENABLED=0`; enable Redis only in its named lane.
- Mesh discovery occurs at service startup, not during config parsing.
- Keep external credentials and DSNs out of logs and committed files.
- Use canonical disposable-schema or isolated-resource helpers; do not create a
  second lifecycle pattern.

## PostgreSQL Catalog Regeneration

Before treating unset `BRAIN_TEST_DSN` as a blocker, check Docker and permitted
native shell access; an MCP-shell denial does not imply native-shell denial.
With artifact writes and test-resource provisioning authorized, reuse the
isolated PG16 helper in `uv run --all-packages python`:

```python
from scripts.test_gate_live import postgres_context
from services.brain.scripts.generate_postgres_v1_catalog import generate

with postgres_context() as dsn:
    generate(dsn)
```

The helper owns startup and cleanup. Generation requires admin privileges and
changes cluster-wide roles: never use production or an unapproved shared server.
Keep the DSN out of logs and committed files. Then verify:

```bash
uv run --all-packages pytest services/brain/tests/test_postgres_catalog_artifact.py services/brain/tests/test_postgres_catalog_generator.py -q --tb=line --strict-markers
```

Run `python3 scripts/test_gate.py live brain` for live proof; it provisions
PostgreSQL but does not regenerate the artifact or export a DSN to your shell.
Keep stale-artifact checks enabled. Report concrete permission, bootstrap, or
scope blockers explicitly.

## Mutation Proof in Review

A test proves a rule only when it fails after the rule is broken. The `impl_reviewer` runs this check; reading the test is not enough.

1. **Pick 4 to 8 targeted mutations** in the first review round: target the rules whose silent failure costs most (tenant/project binding, auth/scope attenuation, fail-closed config/flag check, stream lifecycle cleanup, payload validation, error-code contract). Make the smallest edit that breaks the rule.
2. **Run each mutation alone** against the single scoped pytest file or nodeid that owns the rule (`UV_CACHE_DIR=/tmp/contextunity-uv-cache uv run --all-packages pytest <path>::<test> -q --tb=line`). Do not run the full workspace suite per mutation.
3. **Copy the file aside before editing and copy it back after.** Do not use `git checkout`, `git restore`, or `git stash`: the task under review is uncommitted and its candidate tree must remain identical. Verify `sha256sum` matches the original file at the end and remove the temporary backup from `.acdd/tmp/` or `/tmp/`.
4. **A surviving mutation is a blocking finding.** Reject the review (`kind: defect` or `minor_defect`) so the builder adds or tightens the test; the reviewer never leaves edits in the worktree. A repeat review runs only the prior survivors and mutations of newly changed code.
5. **Check every branch of a filter or guard**: every early return, `any`/`all`, fallback branch, and denial path must have a test that fails if that branch is inverted or deleted.
6. **Report each mutation** in `custom_evidence` (or findings) as `file:line`, the exact mutation applied, and the failing test (or `SURVIVED`).

## Supporting Procedures

- [`docs/testing/test-failure-recovery.md`](docs/testing/test-failure-recovery.md): diagnose and recover from failures.
- [`docs/testing/independent-review.md`](docs/testing/independent-review.md): independent review requirements.
- [`docs/testing/type-checking.md`](docs/testing/type-checking.md): test typing procedure.
- [`docs/architecture/testing-standards.md`](docs/architecture/testing-standards.md): assertion quality and architectural standards.
These documents may explain methodology or implementation, but `TESTS.md`
alone owns taxonomy, placement, markers, and gate selection.
