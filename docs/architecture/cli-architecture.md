---
title: "ContextUnity CLI architecture"
doc_type: architecture
---

# ContextUnity CLI architecture

The `contextunity` package (`packages/cli/src/contextunity/cli/`) is the operator shell for local lifecycle orchestration, operator authentication, diagnostics, memory inspection, and typed remote administration over the Core SDK.

## Configuration layers (`C0 → C3`)

Configuration resolution follows [ADR-0002](../adr/0002-manifest-first-architecture.md) across four strict layers (distinct from the `L0–L4` payload type-boundary model in [type-boundaries.md](type-boundaries.md)).

C0 files are flat `{service}.yml` or `{service}.toml` files. [`read_service_file`](../../packages/core/src/contextunity/core/config/loader.py) resolves each file in this order (first existing file wins):

1. `CU_{SERVICE}_CONFIG_FILE` (explicit file, for example `CU_BRAIN_CONFIG_FILE`).
2. `CU_CONFIG_DIR/{service}.yml|toml` when `CU_CONFIG_DIR` is set.
3. Otherwise the caller's fallback directories (the CLI passes `./.contextunity` then `~/.contextunity`; services default to the working directory).
4. `/etc/contextunity/{service}.yml|toml` (system fallback).

The global `--config-dir <path>` option sets the config directory for one CLI invocation. `contextunity config init` (also run by `contextunity local init`) writes `contextunity.yml` into `CU_CONFIG_DIR` or `~/.contextunity`:

```text
~/.contextunity/
  contextunity.yml     C0 unified file: cli, brain, router, worker, forge, shield, redis sections
  brain.yml            optional per-service override (likewise router.yml, worker.yml, shield.yml, forge.yml)
  credentials.json     operator credential profiles (mode 0600)
```

Secret-like keys are stripped from YAML/TOML; secrets come from environment variables or `.env` (see [environment.md](../environment.md)).

| Layer | Carrier | Authority |
|---|---|---|
| **C0** | `{service}.yml` / `contextunity.yml` + explicit service env vars | Operator/deployment infrastructure, endpoints, secrets, budgets, and boolean feature flags |
| **C1** | `contextunity.project.yaml` (`contextunity/v1alpha10`; `contextunity/v1alpha8` still accepted) | Project identity (`project.id`), `allowed_tenants`, declared graphs, toolkits, and allowlisted profile references |
| **C2** | `router.graph.<id>` | Graph-scoped topology, orchestration roles, and memory/trace bindings |
| **C3** | `router.graph.<id>.nodes[*]` | Node-level model, prompt, and attenuated tool/secret permissions |

> [!IMPORTANT]
> - INV-CLI-CONFIG-ZERO-NETWORK: Configuration loading via [`get_cli_config`](../../packages/cli/src/contextunity/cli/config.py) (backed by [`load_service_config`](../../packages/core/src/contextunity/core/config/factory.py)) performs zero network or mesh probes; runtime feature rollout uses explicit C0 boolean service flags, never `--phase N` runtime switches.

## Key symbols and inputs/outputs

| Symbol | Role | Inputs / Outputs |
|---|---|---|
| [`app`](../../packages/cli/src/contextunity/cli/main.py) | Root Typer CLI entrypoint | Operator flags/subcommands -> local command actions (e.g., `version`, `local up`) or service-backed gRPC/SDK calls with command-specific effects |
| [`get_cli_config`](../../packages/cli/src/contextunity/cli/config.py) | Network-free CLI config loader | Local YAML/env -> validated `CliConfig` |
| [`LocalSupervisor`](../../packages/cli/src/contextunity/cli/local/supervisor.py) | Foreground local stack manager | Local operator profile -> managed local Brain, Router, Worker, and Forge (when installed) processes; probes configured external Shield endpoint |
| [`UserSystemdManager`](../../packages/cli/src/contextunity/cli/local/systemd.py) | Background `systemd --user` manager | Profile name -> user systemd unit lifecycle |
| [`LocalTuiTargetResolver`](../../packages/cli/src/contextunity/cli/local/tui_target.py) | Loopback TUI target resolver | Stored profile -> `LocalTuiTarget(profile, router_url, token)` (the TUI app instantiates [`ServiceHealthReader`](../../packages/core/src/contextunity/core/service_health/reader.py) separately) |
| [`CommandContract`](../../packages/cli/src/contextunity/cli/command_contract_types.py) | Declarative CLI contract metadata | Static command metadata fields consumed by CLI authorization and target-resolution helpers |

## Local lifecycle and startup modes

| Command | Process owner | Purpose |
|---|---|---|
| `contextunity local init [--yes] [--skip-auth]` | CLI | Writes the C0 skeleton, merges `CU_CONFIG_DIR`, `DEV_MODE=true`, and a generated `CU_PLATFORM_SECRET` into `./.env`, then mints the `local` operator profile |
| `contextunity local up [--profile]` | Foreground `LocalSupervisor` (`cli/local/`) | Starts in-process Router (`127.0.0.1:50050`), Brain (`127.0.0.1:50051`, SQLite), Worker (`127.0.0.1:50052`, Huey), and Forge (`127.0.0.1:8300` when installed), and probes any configured external Shield endpoint |
| `contextunity up` | CLI | Resolves `cli.default_target`; the `local` target runs `local up`, `stack:*` targets are rejected |
| `contextunity local start\|status\|stop [--profile]` | `UserSystemdManager` (`systemd --user`) | Background profile-scoped local service lifecycle without PID-file races |
| `contextunity tui` | Loopback read-only Textual client | Attaches to local loopback services via `LocalTuiTargetResolver` and `ServiceHealthReader`, rendering redacted bounded journal logs without minting tokens |
| `contextunity status [--json] [--watch]` | CLI + Core `ServiceHealthReader` | Reports liveness and degradation per service; exits 1 when health cannot be determined or a directly probed local service is not serving |

### Service health source

`contextunity status` and the TUI health panel read one source, [`read_service_health`](../../packages/cli/src/contextunity/cli/service_health.py):

| Configuration | Source | Row shape (`--json`) |
|---|---|---|
| `redis.enabled: true` | Registry rows from `ServiceHealthReader.read` | `ServiceHealthView`: `identity`, `liveness`, `degradation`, `signals` |
| `redis.enabled: false` and `cli.default_target: local` (the `local init` default) | Direct probe of `brain_url`, `router_url`, `worker_url` through the official gRPC health service, and Forge `http://127.0.0.1:<forge.http_port>/healthz` when Forge is installed | `LocalServiceProbe`: `source: "local_direct_probe"`, `service`, `endpoint` (userinfo, query, and fragment redacted), `liveness`, `degradation: "unknown"` |
| `redis.enabled: false` and any other target | None | `[]` (exit 1) |

A direct probe has no registry identity, so it carries no `runtime_id` and its degradation is always `unknown`. `liveness` is `serving`, `not_serving`, `unreachable`, or `unavailable` (endpoint rejected or unresolvable). `local up` runs each local gRPC server as a [`LocalGrpcRuntime`](../../packages/cli/src/contextunity/cli/local/service_process.py), which installs the official health service the probe reads, reports SERVING after start, and reports NOT_SERVING before a graceful stop. `status --watch` repeats until interrupted and exits with the result of its last reading.

### Local write path and default-off Brain features

`contextunity local blackboard-smoke` is the Brain write and read path that works on the default local configuration: it attenuates the stored `local-platform-admin` profile token to `memory:read`/`memory:write` for one tenant and signs it with the `CU_PLATFORM_SECRET` root under the admission rule in [operator-auth.md](../reference/operator-auth.md#permission-model). `synapses.enabled`, `udb.enabled`, `cell_edges.enabled`, `engrams.enabled`, and `engram_view.enabled` default to `false` in Brain. `memory` and `debug` commands that reach a disabled Synapse or UDB gate exit 1 and name the key to set: `synapses.enabled: true` or `udb.enabled: true` in `brain.yml` under `CU_CONFIG_DIR`, or `CU_BRAIN_SYNAPSES_ENABLED=true` / `CU_BRAIN_UDB_ENABLED=true`, followed by a Brain restart.

Dependency-backed stacks (PostgreSQL, Redis, Temporal) run from the repository `docker-compose.yml` or the Ansible deployment in `infrastructure/`; the CLI has no `stack` command group.

> [!IMPORTANT]
> - INV-CLI-OWNED-PROCESS-GROUPS: Local shutdown stops only process groups owned by that [`LocalSupervisor`](../../packages/cli/src/contextunity/cli/local/supervisor.py); it preserves externally started services.

## Operator authorization (`ADR-0017`)

Every CLI command declares its required capability in `CommandContract` (`packages/cli/src/contextunity/cli/command_contracts.py`) and executes through typed Core SDK / gRPC clients rather than direct database or shell shortcuts:

1. **Local bootstrap**: `contextunity local init` (or `contextunity local auth login`) uses `CU_PLATFORM_SECRET` to mint a loopback-only `local-platform-admin` profile (`admin:all`, 24h TTL) used by `local up` and `tui` on `127.0.0.1`.
2. **Project-scoped operator sessions**: `contextunity auth login|status|logout` exchanges credentials via Shield `IssueSessionToken` for short-lived session tokens stored in the `credentials.json` profile file with `0600` permissions, usable against local and `--url` remote targets.

> [!WARNING]
> Invariant: CLI terminal error formatters and managed-child stream forwarders redact CLI-known secrets and suppress raw subprocess credential output before printing to stdout/stderr.

### Planned (S-102, 0.11): audited platform-admin authority

Cross-tenant `admin:all` operations through a `contextunity shield` group (grant/rotate/revoke) are planned to require a verified `platform-admin` principal backed by atomic Shield `SecurityAuditRecord` entries ([S-102](../specs/shield/S-102-shield-cli-admin-and-audit-otlp-export.md)). Neither the `shield` group nor `SecurityAuditRecord` exists today; Shield administration uses the `contextshield` CLI ([shield-policy-sync.md](../runbooks/shield-policy-sync.md)).

## CLI command groups

| Group | Responsibility | Backing owner |
|---|---|---|
| `version`, `up`, `local`, `status`, `tui`, `contracts` | Local startup, health checks, secret-safe diagnostics, and typed command contracts | CLI + Core `ServiceHealthReader` |
| `config`, `auth` | Config initialization and operator credential lifecycle | CLI + Shield |
| `router`, `agent` | Manifest validation (`router validate`), model-pool inspection, registered graph execution (`agent run`), and trace inspection | Router + Brain |
| `memory` | Canonical `BrainCell` search, `CellEdge` traversal and curation, `BrainSynapse`, outcomes, retrieval explanations, and `BrainEngram` curation | Brain |
| `debug`, `fault-spool` | Brain DebugCase inspection and read-only Router FaultSpool state | Brain + Router |
| `forge` | Remote tenant status, traces, memory statistics, and conversation history through the SDK | Brain |
| `tenant` | Tenant listing and per-tenant statistics | Brain |
| `brain` | Brain command namespace (no subcommands registered) | Brain |

Use each command's `--help` output as the exact flag authority.

### Planned command groups

| Group / extension | Planned scope | Milestone |
|---|---|---|
| `docs`, `lab` | `_doc` ingestion and Headless Lab blueprint queries | [B-101](../specs/brain/B-101-headless-lab-memory-kernel.md) (0.8) |
| `lab` planning | `RouterArchitect` candidate planning | [R-301](../specs/router/R-301-routerarchitect-goal-to-dag-planning-and-neuropath.md) (0.9) |
| `tenant` lifecycle | Provisioning, suspension, resume | [S-301](../specs/shield/S-301-tenant-lifecycle-authority.md) (0.10) |
| `shield` | Key/status inspection, rotation, security-evidence queries | [S-102](../specs/shield/S-102-shield-cli-admin-and-audit-otlp-export.md) (0.11) |
| `worker` | Actor status, workflow runs, cancellation, `WorkerTestMan` summaries | [W-202](../specs/worker/W-202-candidate-execution-and-worker-surface.md) (0.11) |
| `forge status\|docs\|review\|lab` | `ForgeLibrarian` docs sync, Review Queues, supervised Lab Mode | [F-202](../specs/forge/F-202-forge-supervised-lab-mode-adapters-and-cli.md) (0.13) |
| `governance` | Memory promotion/deprecation, Memory Linter, `ProblemThread`, `ContextSnapshot`, `ContextSeed` | [B-202](../specs/brain/B-202-contextrank-procedures-eval-governance-and-cli.md) (0.13), [B-501](../specs/brain/B-501-contextseed-universal-package-and-ecosystem-registry.md) (0.14) |
| `tenant` retirement | Verified retirement and legal holds | [S-302](../specs/shield/S-302-tenant-erasure-authority.md) (0.14) |
