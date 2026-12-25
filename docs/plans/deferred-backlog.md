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
