---
id: deferred-backlog
title: "Deferred findings and cross-domain backlog"
doc_type: plan
status: planned
services:
  - core
  - router
---

# Deferred findings and cross-domain backlog

Area: `core` (deferred).

Central registry for out-of-scope defects, technical debt, and architectural findings discovered during task execution or reviews that cannot be fixed under the discovering task's authority.

## Governance rules

1. **Record on discovery**: When a builder or reviewer discovers a defect outside the task's declared scope, they must not perform an unauthorized cross-domain edit. Instead, record the finding here with domain, location, failure condition, and discovering task.
2. **Review before admission**: Milestone and contract authors must check this backlog for open findings in their owning domain and include them in upcoming milestones.
3. **Prune on closure**: When a finding is admitted into an active milestone scope or verified fixed in code, remove its entry from this file.

## Active Findings

`DEF-001` is tracked in [P-101](../milestones/P-101-cli-diagnostics-manifest-and-stream-hygiene.md) and `DEF-002` in [P-001](../milestones/P-001-token-identity-unification.md). The platform findings of the 2026-12-03 audit are admitted into milestones; the entries below have no platform owner.

### DEF-006: host projects pin stale or missing platform packages

- **Domain**: sibling host projects under `projects/` (not part of this repository).
- **Location**: the library project pins `core>=0.8.1` and imports `contextunity.base.*` (renamed to the KB extension); the ethicalstylist project pins `>=0.7.0`; the nszu project references nonexistent paths and its manifest fails validation on `router.config.policy`.
- **Failure condition**: those projects do not install or validate against the current lockstep platform release.
- **Discovering source**: audit 2026-12-03 (`X4`).
- **Owner action**: each project repository fixes its pins and manifest; the platform side is covered by the extension compatibility contract `BKL-CORE-012`.

### DEF-007: Temporal frontend has no authentication or TLS

- **Domain**: deployment infrastructure (`P-30x`).
- **Location**: `infrastructure/ansible/roles/temporal/` runs `temporal server start-dev` on `temporal_bind_ip:7233`.
- **Failure condition**: `INV-INFRA-AUTHENTICATED-STORES` requires authentication and TLS for Temporal endpoints reachable from another host; the frontend accepts plaintext, unauthenticated gRPC from any host that reaches the internal interface.
- **Discovering source**: P-302 blueprint (coordinator decision: out of P-302 scope).
- **Owner action**: a deployment milestone replaces `start-dev` with `temporal-server` and a YAML config carrying frontend mTLS and authorization, and moves Worker/Router clients to TLS.

### DEF-008: platform PKI does not issue the certificates the hardened roles require

- **Domain**: deployment infrastructure (`P-30x`).
- **Location**: `infrastructure/generate-certs.sh`; `roles/postgres` (Debian default certificate); `roles/redis` (expects `redis.crt`/`redis.key`); `roles/cu_service/tasks/tls.yml` (expects `clients/<inventory_hostname>.crt|key`).
- **Failure condition**: the script issues one shared `client.crt` and no Redis server certificate, so operators issue per-host client certificates and a Redis certificate whose SAN names each `cu_redis_host` by hand; PostgreSQL clients use `sslmode=require` against an unverifiable certificate.
- **Discovering source**: P-302 task builds and reviews.
- **Owner action**: extend certificate generation to per-host client certificates, a Redis server certificate, and a PostgreSQL server certificate from the platform CA, then move PostgreSQL clients to `sslmode=verify-full`.

### DEF-009: `memory synapses` commands do not render disabled Brain feature gates

- **Domain**: `cli` (`packages/cli`).
- **Location**: `synapses_app` in `packages/cli/src/contextunity/cli/commands/memory.py`; `FeatureGateGroup` in `packages/cli/src/contextunity/cli/feature_gates.py`.
- **Failure condition**: with the Brain feature disabled, `contextunity memory synapses record` and `query` let `PlatformServiceError` propagate; the CLI command contract registry promises exit code 1 and the configuration key to enable.
- **Discovering source**: P-306 blueprint, from the `record` and `query` rows of `test_default_off_brain_feature_exits_with_config_remedy`.
- **Owner action**: register the `synapses` group with `FeatureGateGroup`, then remove the strict xfail marks that P-306 places on those two rows.

### DEF-010: `agent run` refers to a `--token` option that it does not offer

- **Domain**: `cli` (`packages/cli`).
- **Location**: the refusal message and `_local_execution_client` docstring in `packages/cli/src/contextunity/cli/commands/agent.py`.
- **Failure condition**: the refusal of a platform-bound operator tells the user to supply a bearer through `--token` or `CU_TOKEN`; the command accepts `--token-file`.
- **Discovering source**: P-306 task `migrate-router-and-graph-first-inproc-suite`.
- **Owner action**: name `--token-file` in both texts and in the `"--token or CU_TOKEN"` assertion of `tests/integration_inproc/test_agent_run_admission_commands.py`.

### DEF-011: `ToolExecutorStream` tracks a stream before its own auth check

- **Domain**: `router` (`services/router`).
- **Location**: `StreamMixin.ToolExecutorStream` in `services/router/src/contextunity/router/service/mixins/stream.py`.
- **Failure condition**: the handler calls `track_stream` before the auth check and aborts outside the `try`/`finally` that calls `untrack_stream`, so a call that reaches the handler without an auth context leaves its entry in the process-wide manager. The production server rejects such calls in `RouterPermissionInterceptor` before the handler runs; a server built without that interceptor, as in tests, is affected. A leftover entry makes `drain_all` wait its full 1.5 s limit at shutdown.
- **Discovering source**: P-306 integration review.
- **Owner action**: check the auth context before `track_stream`, or move the check inside the `try`; then remove the per-test manager from `tests/integration_inproc/test_router_stream_executors_inproc.py`.

### DEF-012: tests assert wall-clock limits that a loaded machine exceeds

- **Domain**: `router` tests (`services/router/tests`, `tests/integration_inproc`).
- **Location**: `test_fifty_reads_preserve_tenant_results_and_limits` in `services/router/tests/unit/cortex/test_brain_read_control_plane.py` (95th-percentile latency at most 50 ms); `ShieldGrpcHarness.start` in `tests/integration_inproc/router_shield_client_grpc_support.py` (one second to become ready).
- **Failure condition**: the tests fail without a code defect: the first measured 221 ms on a loaded machine, and the Shield start limit expired once under load.
- **Discovering source**: P-306 verification runs.
- **Owner action**: prove the bound structurally or measure it in a benchmark.

### DEF-013: tests pass when the protection they cover is removed

- **Domain**: `brain` and `router` tests (`tests/integration_inproc`, `services/router/tests`).
- **Location and failure condition**:
  - `test_ingest_document_rejects_payload_tenant_spoofing` in `tests/integration_inproc/test_braincell_canonical_surface_inproc.py` reads back only `documentation` kind and source, while a `tenant-a` write is stored as `document`/`manual`, so a write that precedes the denial goes unnoticed.
  - The covering tests pass without the prompt-lookup tenant check in `IntrospectRegistrations` (`service/mixins/introspection.py`).
  - They pass when `resolve_node_prompt` (`cortex/prompt_source.py`) falls back to the manifest prompt after Shield returns an empty one.
  - They pass when `get_shield_check_channel` (`service/shield_check.py`) keeps the cached channel after the Shield URL changes.
- **Discovering source**: P-306 reviews of `migrate-router-and-graph-first-inproc-suite` and `eliminate-cross-layer-test-imports`.
- **Owner action**: read `tenant-a` cells back without kind and source filters, and add the three Router cases to the existing contract tests.

### DEF-014: local test gate and live-test hygiene gaps

- **Domain**: test gate and CI (`scripts/`, `tests/integration/router`).
- **Location and failure condition**:
  - `scripts/test_gate.py`: 11 Router cases (1 compiler registration, 7 prompt source, 2 secure node, 1 stream executor) live in `tests/integration_inproc`, which the Router owner lane does not run and the root lane ignores. The local hooks skip them; CI runs them.
  - `postgres_context` in `scripts/test_gate_live.py` calls `compose ps` and `compose port` without the environment that holds `CU_ISOLATED_POSTGRES_PASSWORD`, which the Compose file requires. Without that variable in the caller's shell it reports that the isolated PostgreSQL container is unavailable.
  - `tests/integration/router/test_register_manifest_foreign_project.py` and `test_registration_rollback.py` leave 6 `router:registrations:manifest-*` keys per run in database 15 of the local-dev Redis, whose volume persists.
- **Discovering source**: P-306 reviews of `eliminate-cross-layer-test-imports` and `zero-ratchet-enforcement`.
- **Owner action**: add the in-process Router cases to the local Router lane, pass the Compose environment to `ps` and `port`, and delete the registration keys in the two live tests.

### DEF-015: in-process tests leave Router process state behind

- **Domain**: `router` tests (`tests/integration_inproc`).
- **Location**: `graph_registry` in `services/router/src/contextunity/router/core/registry.py`; the per-tenant `_brain_clients` cache in `services/router/src/contextunity/router/modules/tools/brain_trace_tools.py`.
- **Failure condition**: 11 in-process tests leave graphs registered, and 4 leave a cached `BrainClient` per tenant. The cache is keyed by tenant and token id, so a later test that repeats both receives a client for a stopped server. No run has failed because of this.
- **Discovering source**: P-306 `polish`, from a comparison of process state before and after each test.
- **Owner action**: clear both in `RouterHarness` teardown or an autouse fixture of the in-process suite.

### DEF-016: a manifest with a resolved `prompt_ref` fails Core bootstrap validation

- **Domain**: `core` (`packages/core`).
- **Location**: `resolve_prompt_refs` in `packages/core/src/contextunity/core/sdk/bootstrap/manifest.py`; `_register_and_start_impl` and `register_and_start` in `packages/core/src/contextunity/core/sdk/bootstrap/api.py`; `RouterGraphConfig` in `packages/core/src/contextunity/core/manifest/router.py`.
- **Failure condition**: bootstrap writes resolved text into the graph `config` as `<node>_prompt` (and `<node>_sub_prompts` for `prompt_variants_ref`), then validates the manifest against `RouterGraphConfig`, which forbids unknown keys: `router.graph.<graph>.config.<node>_prompt: Extra inputs are not permitted`. With the default `graceful_fallback=True`, `register_and_start` logs the error and returns `None`, so the project runs without a Router registration. With Shield enabled the failure comes before `extract_node_prompts` and `put_prompts_to_shield`, so the startup copy of prompts to Shield does not happen either. `extract_node_prompts` and `sanitize_router_registration_bundle` handle only `<node>_prompt`: variant prompts are not copied to Shield and stay in the Router bundle. The packaged example manifest, the KB extension, and several sibling host projects declare `prompt_ref`.
- **Discovering source**: P-305 blueprint; reproduced with the live KB manifest and substituted prompt text.
- **Owner action**: carry resolved prompt text outside the typed graph `config` until the bundle is generated, or admit it through a typed field. With Shield enabled, bootstrap copies every prompt, variants included, to Shield and the Router bundle carries only references and versions. Without Shield, Router reads `<node>_prompt` and `<node>_sub_prompts` from the bundle `config`. Prove it with `register_and_start` on the packaged example, with Shield enabled and disabled, for both `prompt_ref` and `prompt_variants_ref`. Decide whether a failed bootstrap stays a log line. Close it before `BS-006`.

### DEF-017: `StreamAgent` fails when runtime evidence is enabled

- **Domain**: `router` (`services/router`).
- **Location**: `replay_astream_event_to_tracer` in `services/router/src/contextunity/router/modules/observability/astream_tracer_replay.py`; its call in `services/router/src/contextunity/router/service/mixins/execution/agent.py`.
- **Failure condition**: with `runtime_evidence_v1` enabled, LangGraph already delivers node events to the recorder through callbacks, and the replay delivers them again. The replay skips a start event whose run id is known, but not an end event, so the first node end raises `attempt was not started or is already terminal` and the stream ends with `INVALID_ARGUMENT`. `ExecuteAgent` on the same graph succeeds, and `StreamAgent` succeeds with the setting off. No in-process test streams a compiled graph.
- **Discovering source**: P-305 blueprint; reproduced through `RouterHarness` on a one-node graph.
- **Owner action**: feed each event to the recorder once, for end and error events as well as start events, and add an in-process `StreamAgent` test on a compiled graph with runtime evidence on and off.

### DEF-018: the `contextunity-core` wheel ships no `py.typed` marker

- **Domain**: `core` (`packages/core`).
- **Location**: `packages/core/pyproject.toml` (`package-data` and the `Typing :: Typed` classifier); the missing file belongs in `packages/core/src/contextunity/core/`.
- **Failure condition**: the package declares the marker, but the file does not exist, so type checkers in extensions treat Core and `contextunity.core.testing` as untyped.
- **Discovering source**: P-305 review of `core-testing-builders`, from the contents of a built wheel.
- **Owner action**: add the marker, assert its presence in a built wheel, and check the extensions for newly visible type errors.
