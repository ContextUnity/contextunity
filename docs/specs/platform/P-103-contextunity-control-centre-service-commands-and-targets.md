---
id: P-103
title: '`contextunity` as the Control Centre: Installed Service Commands Shown Once, and Named Targets'
doc_type: contract
status: planned
services:
- core
- cli
- brain
- router
- worker
- shield
- forge
release: '0.7'
depends_on:
- P-101
- P-102
- R-104
guidance:
  hitl: pro
owners:
- packages/cli/src/contextunity/cli/plugins.py
- packages/cli/src/contextunity/cli/client.py
- packages/cli/pyproject.toml
- packages/core/src/contextunity/core/targets/
- packages/core/src/contextunity/core/service_description.py
- packages/core/src/contextunity/core/config/paths.py
- packages/core/tests/test_targets.py
- packages/core/tests/test_service_description.py
- packages/core/pyproject.toml
- packages/core/src/contextunity/core/cli/main.py
- services/brain/pyproject.toml
- services/brain/src/contextunity/brain/cli.py
- services/brain/src/contextunity/brain/service_description.py
- services/router/pyproject.toml
- services/router/src/contextunity/router/cli/
- services/router/src/contextunity/router/service_description.py
- services/router/tests/unit/test_model_catalog_cli.py
- services/worker/pyproject.toml
- services/worker/src/contextunity/worker/cli.py
- services/worker/src/contextunity/worker/service_description.py
- services/shield/pyproject.toml
- services/shield/src/contextunity/shield/cli.py
- services/shield/src/contextunity/shield/service_description.py
- services/forge/pyproject.toml
- services/forge/src/contextunity/forge/cli/
- services/forge/src/contextunity/forge/__main__.py
- services/forge/src/contextunity/forge/service_description.py
- tests/contracts/test_service_command_objects.py
- .acdd/lint/rules.yaml
- docs/architecture/router-architecture.md
- docs/guides/router-model-extension-guide.md
- packages/cli/src/contextunity/cli/main.py
- packages/cli/src/contextunity/cli/commands/router.py
- packages/cli/src/contextunity/cli/commands/forge.py
- packages/cli/src/contextunity/cli/commands/brain.py
- packages/cli/src/contextunity/cli/command_contracts.py
- packages/cli/src/contextunity/cli/command_contract_registry_tooling.py
- packages/cli/tests/test_service_command_mounting.py
- packages/cli/tests/test_platform_surface_commands.py
- packages/cli/tests/test_forge_commands.py
- packages/cli/tests/test_contracts_command.py
- docs/architecture/cli-architecture.md
- packages/cli/src/contextunity/cli/auth.py
- packages/cli/src/contextunity/cli/operator_policy.py
- packages/cli/src/contextunity/cli/config.py
- packages/cli/src/contextunity/cli/commands/
- packages/cli/src/contextunity/cli/introspection_client.py
- packages/cli/src/contextunity/cli/tui/
- packages/cli/src/contextunity/cli/local/tui_target.py
- packages/cli/src/contextunity/cli/command_contract_registry_platform.py
- packages/cli/tests/test_cli_config_isolation.py
- packages/cli/tests/test_cli_target_resolution.py
- packages/cli/tests/test_local_tui_target.py
- packages/cli/tests/test_service_health_status.py
- docs/reference/operator-auth.md
- docs/environment.md
- packages/cli/tests/test_packaging_surface.py
- tests/contracts/test_cli_distribution_contract.py
- packages/cli/README.md
- docs/development/release.md
invariants:
- 'INV-CLI-SERVICE-COMMANDS-DEFINED-ONCE: Each service defines its commands in one command object; its own console script runs it and the contextunity.commands entry point publishes the same object, which contextunity mounts as a group named after the service. No service command is defined in the CLI package, and the per-service console scripts are permanent.'
- 'INV-CLI-CORE-ONLY-DEPENDENCY: contextunity-cli is the only package that installs the contextunity command; it declares no service distribution as a base dependency, and its source imports no service package.'
- 'INV-TARGET-SINGLE-RESOLVER: One Core resolver maps a target name to a place (local, remote, or absent) per service; commands, status, and the TUI take addresses only from it, using existing P-102 credential and target-binding mechanisms.'
---

# `contextunity` as the Control Centre: Installed Service Commands Shown Once, and Named Targets

## Outcome and Purpose

Deliver sections 1 and 2 of
[ADR-0024](../../adr/0024-single-platform-command-targets-and-run-modes.md).

After this milestone:

- Each service keeps its own command (`contextbrain`, `contextrouter`,
  `contextworker`, `contextshield`, `contextunity-forge`, `contextunity-core`)
  unchanged and permanently. It is how you manage a service on a host without
  the CLI package.
- `contextunity` comes only from `contextunity-cli`. It shows its own commands
  plus the commands of every installed service: `contextunity brain serve` is
  exactly `contextbrain serve`.
- `contextunity-cli` installs with Core alone; `contextunity-cli[local]`
  installs all five services.
- Operators pick a named target instead of raw `--url` flags, and every
  command, `status`, and the TUI read the same target while reusing the
  existing `P-102` credential profiles and target-binding checks.
- `contextunity local up` still starts services the way it does today; that
  changes in
  [P-104](P-104-service-owned-local-start-run-modes-and-launch-lock.md).

This milestone replaces the rejected local-mode proposal that previously held
this number. It closes the second `INV-CLI-ISOLATION` exclusion that
[P-102](archive/P-102-cli-operator-credential-hardening.md) (completed) admitted for audit item `X2`
(the Router model-catalog import in the shared CLI).

Authority: [ADR-0024](../../adr/0024-single-platform-command-targets-and-run-modes.md),
[ADR-0017](../../adr/0017-auth-runtime-postures-and-signed-project-binding.md),
[ADR-0023](../../adr/0023-unified-model-catalog-multimodal-tiers-and-pool-manifest-integration.md),
[CLI architecture](../../architecture/cli-architecture.md).

### Current reality

- `contextunity-cli` declares Brain, Router, Worker, Forge, and the Brain
  embedding extras as base dependencies.
- The CLI has its own `router`, `forge`, and `brain` groups that do not show
  the services' own commands; the CLI `forge` group repeats views that Forge's
  own command already has, and the CLI `router` group imports Router's model
  catalog.
- `CLIClient`, `status`, and `LocalTuiTargetResolver` each find services and
  tokens differently; `--url` and `--profile` are independent inputs.

### Non-goals

- Removing, renaming, or deprecating any per-service console script.
- A `contextunity` command in any package other than `contextunity-cli`.
- Any change to how `local up` starts processes, `run_mode`, and the
  `local up` switch (P-104).
- The SDK split and the umbrella package
  ([P-205](P-205-lightweight-sdk-packaging-and-lazy-imports.md)).
- New token types or production-side checks.
- Edits to the protected root `pyproject.toml` and `uv.lock`: the lock refresh
  that follows the CLI dependency change needs separate operator approval.

---

## Tasks in this milestone

### task: core-targets-and-service-descriptions

```yaml
task_ref: core-targets-and-service-descriptions
target: "Add named targets to the C0 configuration, the single target resolver, and the small service description that local up reads (reusing existing P-102 credential storage)"
contract_revision: 1
depends_on:
  - P-102:operator-credential-target-binding
  - P-102:profile-default-alignment
  - P-102:atomic-secret-files-and-masking
tags: [default]
scope:
  - packages/core/src/contextunity/core/targets/
  - packages/core/src/contextunity/core/service_description.py
  - packages/core/src/contextunity/core/config/paths.py
  - packages/core/tests/test_targets.py
  - packages/core/tests/test_service_description.py
status: planned
invariants:
  - "INV-TARGET-SINGLE-RESOLVER"
acceptance_criteria:
  - "GIVEN a C0 file declaring targets WHEN a target is resolved THEN each of the five services has exactly one place (local, remote, or absent); a local entry carries its run mode (light unless stated) and a remote entry carries its address and TLS expectation; an unknown service, a remote entry without an address, or a secret-like key fails closed with a typed ConfigurationError naming the field."
  - "GIVEN no target configuration WHEN the built-in local target is resolved for a given set of installed services THEN installed services are local in light mode and every other service is absent."
  - "GIVEN an explicit target option, CU_TARGET, a configured default, or none WHEN the active target is resolved THEN precedence is option, environment, configured default, built-in local; an unknown target name fails closed listing the known targets; an absent service yields a typed service-unavailable error and never a default address."
  - "GIVEN installed packages that publish contextunity.services entry points WHEN the descriptions are read THEN each validates (name, port, transport, health check, start command reference, services it needs and can use) without importing the service; a duplicate name or invalid description fails closed naming the package."
```

### task: service-command-objects-and-descriptions

```yaml
task_ref: service-command-objects-and-descriptions
target: "Publish each service's one command object and its service description through entry points, keep the service console scripts on the same object, and move the model-catalog listing into Router's commands"
contract_revision: 1
depends_on:
  - core-targets-and-service-descriptions
  - R-104:router-dead-code-layering-and-perf
tags: [default]
scope:
  - packages/core/pyproject.toml
  - packages/core/src/contextunity/core/cli/main.py
  - services/brain/pyproject.toml
  - services/brain/src/contextunity/brain/cli.py
  - services/brain/src/contextunity/brain/service_description.py
  - services/router/pyproject.toml
  - services/router/src/contextunity/router/cli/
  - services/router/src/contextunity/router/service_description.py
  - services/router/tests/unit/test_model_catalog_cli.py
  - services/worker/pyproject.toml
  - services/worker/src/contextunity/worker/cli.py
  - services/worker/src/contextunity/worker/service_description.py
  - services/shield/pyproject.toml
  - services/shield/src/contextunity/shield/cli.py
  - services/shield/src/contextunity/shield/service_description.py
  - services/forge/pyproject.toml
  - services/forge/src/contextunity/forge/cli/
  - services/forge/src/contextunity/forge/__main__.py
  - services/forge/src/contextunity/forge/service_description.py
  - tests/contracts/test_service_command_objects.py
  - .acdd/lint/rules.yaml
  - docs/architecture/router-architecture.md
  - docs/guides/router-model-extension-guide.md
status: planned
invariants:
  - "INV-CLI-SERVICE-COMMANDS-DEFINED-ONCE"
acceptance_criteria:
  - "GIVEN each of the five services and Core WHEN its console script entry and its contextunity.commands entry point are resolved THEN both refer to the same command object (asserted by identity), and the console script behaves exactly as before this milestone."
  - "GIVEN a package that ships commands WHEN its dependencies are inspected THEN it declares its command-line library itself and does not rely on Core to provide it."
  - "GIVEN each service's description module WHEN acdd lint --categories arch runs THEN the module imports only Core and the standard library."
  - "GIVEN Router's command object and an operator catalog path WHEN the model-catalog listing runs through contextrouter THEN it prints the bounded, operator-approved catalog through the Router-owned loader; a missing, invalid, or out-of-root catalog exits non-zero (ADR-0023 ownership unchanged)."
  - "GIVEN Forge's console script WHEN it is invoked with no arguments THEN it still starts the dashboard as today, and its operator views are commands of the same object."
```

### task: contextunity-mounts-installed-service-commands

```yaml
task_ref: contextunity-mounts-installed-service-commands
target: "Make contextunity mount every installed service's published command object as a group, loaded only when used, and remove the CLI's own copies of service commands"
contract_revision: 1
depends_on:
  - service-command-objects-and-descriptions
  - P-102:cli-isolation-lint
  - P-101:cli-safe-diagnostics
tags: [default]
scope:
  - packages/cli/src/contextunity/cli/plugins.py
  - packages/cli/src/contextunity/cli/main.py
  - packages/cli/src/contextunity/cli/commands/router.py
  - packages/cli/src/contextunity/cli/commands/forge.py
  - packages/cli/src/contextunity/cli/commands/brain.py
  - packages/cli/src/contextunity/cli/command_contracts.py
  - packages/cli/src/contextunity/cli/command_contract_registry_tooling.py
  - packages/cli/tests/test_service_command_mounting.py
  - packages/cli/tests/test_platform_surface_commands.py
  - packages/cli/tests/test_forge_commands.py
  - packages/cli/tests/test_contracts_command.py
  - .acdd/lint/rules.yaml
  - docs/architecture/cli-architecture.md
status: planned
invariants:
  - "INV-CLI-SERVICE-COMMANDS-DEFINED-ONCE"
  - "INV-CLI-CORE-ONLY-DEPENDENCY"
acceptance_criteria:
  - "GIVEN contextunity-cli and one service installed WHEN contextunity <service> <command> runs THEN it executes the service's published command object with the same options, output, and exit code as the service's own console script (table-driven over each service's commands)."
  - "GIVEN contextunity start-up or its help listing WHEN no service command is invoked THEN no service module is imported (asserted through loaded-module inspection); the listing shows installed services and marks the others as not installed."
  - "GIVEN a service group that is not installed WHEN it is invoked THEN contextunity exits non-zero and names the package that provides it; two packages publishing the same group name fail closed naming both."
  - "GIVEN the CLI's former router, forge, and brain groups WHEN this task completes THEN the CLI package defines no command under a service's name; every command those groups offered is available from the owning service's command object, and a command name that would collide fails the contract test."
  - "X2 closure (P-102 exclusion 2): GIVEN packages/cli WHEN acdd lint --categories arch runs THEN no CLI module imports contextunity.router or any other service package, and the commands/router.py exclusion is removed from the isolation rule."
```

### task: cli-commands-status-and-tui-over-targets

> Note: B-001 left these CLI items to this task. Move `memory engrams edges create|revise|inspect` from `commands/engrams.py` beside `memory edges list` in `commands/cell_edges.py`, and add their `CommandContract` entries (admit `command_contract_registry_memory.py` first). Report missing or unknown profile and token-source errors from `commands/_options.py` as CLI diagnostics instead of an uncaught `ConfigurationError`. An MCP tool for CellEdge curation has no owner yet; decide whether one is needed.

```yaml
task_ref: cli-commands-status-and-tui-over-targets
target: "Make every contextunity command, status, and the TUI read the active target using existing P-102 credential and target-binding mechanisms, and add the target command group replacing raw URL options"
contract_revision: 1
depends_on:
  - core-targets-and-service-descriptions
  - contextunity-mounts-installed-service-commands
  - P-102:cli-isolation-lint
  - P-101:cli-safe-diagnostics
tags: [default]
scope:
  - packages/cli/src/contextunity/cli/client.py
  - packages/cli/src/contextunity/cli/auth.py
  - packages/cli/src/contextunity/cli/operator_policy.py
  - packages/cli/src/contextunity/cli/config.py
  - packages/cli/src/contextunity/cli/commands/
  - packages/cli/src/contextunity/cli/introspection_client.py
  - packages/cli/src/contextunity/cli/tui/
  - packages/cli/src/contextunity/cli/local/tui_target.py
  - packages/cli/src/contextunity/cli/command_contract_registry_platform.py
  - packages/cli/tests/test_cli_config_isolation.py
  - packages/cli/tests/test_cli_target_resolution.py
  - packages/cli/tests/test_local_tui_target.py
  - packages/cli/tests/test_service_health_status.py
  - docs/reference/operator-auth.md
  - docs/environment.md
status: planned
invariants:
  - "INV-TARGET-SINGLE-RESOLVER"
acceptance_criteria:
  - "GIVEN any CLI-owned command WHEN it builds an SDK client THEN the address comes from the active target's entry for that service and is validated with the existing P-102 operator_policy and credential profile checks; an address from a working-directory .env is refused, and a command addressed to an absent service exits non-zero with the typed service-unavailable message."
  - "GIVEN a mixed target (for example Router local, Brain remote, Forge absent) WHEN status runs THEN each service is listed with its place, run mode where known, and health; absent services are listed as absent; the JSON form carries the same fields."
  - "GIVEN the same mixed target WHEN the TUI starts THEN it shows health and introspection for every non-absent service, shows logs only for local services, stays read-only, and mints no token."
  - "GIVEN the target command group WHEN an operator lists, shows, adds, edits, or selects a target THEN the C0 file changes atomically with owner-only permissions, no secret is written to it, and addresses are printed through the P-101 redaction path."
  - "GIVEN auth login and existing credential profiles WHEN authenticating against a remote target THEN the existing credentials.json profile and P-102 target-binding mechanisms are reused without a new per-target/per-service token store; CLI-owned commands no longer accept raw --url overrides."
subtasks:
  - subtask_ref: client-and-commands
    title: "Route CLIClient and every CLI-owned command group through the resolved target, keeping existing P-102 profile/token binding and removing raw URL overrides"
  - subtask_ref: status-and-tui
    title: "List services by place in status and attach the TUI to the same target, replacing the loopback-only resolver"
  - subtask_ref: target-commands-and-docs
    title: "Add the target command group and reconcile operator-auth and environment docs"
```

### task: cli-core-only-packaging

```yaml
task_ref: cli-core-only-packaging
target: "Remove service distributions from the CLI base dependencies and declare the tui and local extras"
contract_revision: 1
depends_on:
  - contextunity-mounts-installed-service-commands
  - cli-commands-status-and-tui-over-targets
tags: [default]
scope:
  - packages/cli/pyproject.toml
  - packages/cli/tests/test_packaging_surface.py
  - tests/contracts/test_cli_distribution_contract.py
  - packages/cli/README.md
  - docs/development/release.md
status: planned
invariants:
  - "INV-CLI-CORE-ONLY-DEPENDENCY"
acceptance_criteria:
  - "GIVEN an isolated environment with only contextunity-cli installed WHEN contextunity runs THEN its own commands are listed, a command against a remote target works, and no service distribution or embedding runtime is installed."
  - "GIVEN an isolated environment with only one service installed WHEN its console script runs THEN it works and no contextunity command exists; adding contextunity-cli adds contextunity with that service's group."
  - "GIVEN the tui extra is not installed WHEN the tui command runs THEN it exits non-zero naming the extra; GIVEN the local extra WHEN resolved THEN it installs all five services, the Brain embedding and vector extras, the TUI, and the reload watcher at the same version."
  - "GIVEN a full install through the local extra WHEN local up runs THEN it behaves as before this milestone."
```
