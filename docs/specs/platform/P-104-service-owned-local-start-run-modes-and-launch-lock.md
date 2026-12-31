---
id: P-104
title: Services Start Themselves for `local up`, Light and Full Run Modes With the Same Features, and the `local up` Switch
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
- P-103
- P-301
- P-302
- B-001
- B-002
- S-001
- S-003
- F-002
- W-001
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/run_mode.py
- packages/core/src/contextunity/core/local_start.py
- packages/cli/src/contextunity/cli/local/supervisor.py
- services/brain/src/contextunity/brain/local.py
- services/router/src/contextunity/router/local.py
- services/worker/src/contextunity/worker/local.py
- services/shield/src/contextunity/shield/local.py
- services/forge/src/contextunity/forge/local.py
- packages/core/src/contextunity/core/host_store/
- packages/core/src/contextunity/core/config/paths.py
- packages/core/src/contextunity/core/config/models.py
- packages/core/src/contextunity/core/config/factory.py
- packages/core/src/contextunity/core/security/backend_resolver.py
- packages/core/src/contextunity/core/sdk/clients/_base.py
- packages/core/tests/test_run_mode.py
- packages/core/tests/test_local_start.py
- packages/core/tests/test_host_store_same_behaviour.py
- infrastructure/ansible/roles/cu_service/
- infrastructure/ansible/tests/test_security_deployment.py
- docker-compose.yml
- .acdd/lint/rules.yaml
- tests/contracts/test_run_mode_docs.py
- docs/architecture/local-prod-parity.md
- services/brain/src/contextunity/brain/service/local.py
- services/brain/src/contextunity/brain/service/composition.py
- services/brain/src/contextunity/brain/search_cells.py
- services/brain/tests/test_local_start.py
- services/brain/tests/test_storage_parity.py
- services/brain/tests/test_backend_contract_parity.py
- services/brain/tests/light_full/
- tests/integration/brain/
- docs/architecture/brain-service.md
- services/router/src/contextunity/router/service/local.py
- services/router/src/contextunity/router/core/config/main.py
- services/router/src/contextunity/router/cortex/memory/auto_extract_coordination.py
- services/router/tests/unit/test_local_start.py
- services/router/tests/light_full/
- services/worker/src/contextunity/worker/core/temporal_client.py
- services/worker/tests/test_local_start.py
- services/worker/tests/light_full/
- tests/integration/router/
- tests/integration/worker/
- docs/architecture/router-architecture.md
- docs/architecture/worker-temporal.md
- services/shield/src/contextunity/shield/service/interceptors.py
- services/shield/tests/test_local_start.py
- services/shield/tests/light_full/
- services/forge/src/contextunity/forge/app.py
- services/forge/src/contextunity/forge/dashboard/
- services/forge/tests/test_local_start.py
- services/forge/tests/light_full/
- docs/architecture/shield-service.md
- docs/architecture/forge-service.md
- packages/cli/src/contextunity/cli/local/
- packages/cli/src/contextunity/cli/main.py
- packages/cli/src/contextunity/cli/watcher.py
- packages/cli/src/contextunity/cli/commands/config.py
- packages/cli/src/contextunity/cli/commands/local_auth.py
- packages/cli/src/contextunity/cli/command_contract_registry_platform.py
- packages/cli/tests/test_local_supervisor.py
- packages/cli/tests/test_local_credentials_gate.py
- packages/cli/tests/test_local_config_init.py
- packages/cli/tests/test_local_systemd.py
- tests/integration/cli/test_local_up_process.py
- docs/architecture/cli-architecture.md
- docs/architecture/security-model.md
- docs/environment.md
- docs/reference/operator-auth.md
- packages/cli/README.md
invariants:
- 'INV-RUN-MODE-ADAPTERS-ONLY: Each service''s run_mode (light or full) is ordinary C0 configuration that selects storage, engine, and coordination only; it never changes an authentication or authorization decision, and light mode is valid for a deployed single-host installation.'
- 'INV-RUN-MODE-SAME-FEATURES: Every capability of a service returns the same results and typed errors and has the same effects in light and in full mode; each service passes one suite whose test bodies run unchanged against both, and the only permitted differences are the written operational limits of light mode.'
- 'INV-LOCAL-START-SERVICE-OWNED: Only a service''s own local start module sets local_mode, and only when started by local up; no production module reads local_mode to choose storage, engine, or coordination.'
- 'INV-LOCAL-CHILD-PROCESS-ONLY: local up runs every selected service as a separate process started from the service''s own description; the CLI package imports no service package, so INV-CLI-ISOLATION holds with zero exclusions.'
- 'INV-LOCAL-UP-SWITCH: local up and the service local start modules refuse to run unless the configuration directory states that local up is allowed, which only local init writes; a directory without the statement forbids it, and deployed configuration templates state the prohibition.'
---

# Services Start Themselves for `local up`, Light and Full Run Modes With the Same Features, and the `local up` Switch

## Outcome and Purpose

Deliver sections 3, 4, and 5 of
[ADR-0024](../../adr/0024-single-platform-command-targets-and-run-modes.md).

After this milestone:

- Every service has a `run_mode` setting: `light` (SQLite, Huey, no external
  infrastructure) or `full` (PostgreSQL, Temporal, Redis). Both are permanent.
  The same features work in both, proven by one test suite per service.
- `run_mode: light` is a supported way to run a small installation on one VPS.
- `contextunity local up` starts each service as its own process using the
  service's own start command, for exactly the services the target marks
  `local`, and a started service can use a `remote` service with the
  operator's token for that target.
- `local up` is refused on a host unless `contextunity local init` enabled it.

This milestone closes the first `INV-CLI-ISOLATION` exclusion that
[P-102](archive/P-102-cli-operator-credential-hardening.md) admits for audit item `X2`
(the `cli/local/` code that runs services inside the CLI).

Authority: [ADR-0024](../../adr/0024-single-platform-command-targets-and-run-modes.md),
[ADR-0017](../../adr/0017-auth-runtime-postures-and-signed-project-binding.md),
[local-prod-parity.md](../../architecture/local-prod-parity.md),
[CLI architecture](../../architecture/cli-architecture.md).

### Current reality

- `local_mode` decides both infrastructure (SQLite, Huey, no Redis) and the
  ADR-0017 authentication rules; about twenty modules branch on it.
- `LocalSupervisor` imports service factories, runs them inside the CLI
  process, and resets their configuration by module name.
- Light infrastructure lacks features: Brain search and tenant-partition
  differences, an inline non-idempotent Huey engine without schedules (audit
  `W4`), Router memory auto-extraction that refuses to run without Redis,
  revocation checks skipped without Redis, and a Shield path without a master
  key.

### Relationship to W-001

[W-001](../worker/W-001-worker-actors-registry-and-dual-runtime-parity.md) owns
`services/worker/src/contextunity/worker/engines/` and brings the Huey engine
to the same behaviour as Temporal (a real queue, the durable run record,
schedules). Huey is the permanent light-mode engine and is not replaced or
removed here. This milestone adds the suite that W-001's result must pass.

### Non-goals

- New token types, new identities, or new production-side checks. A started
  service uses an existing token for a `remote` service.
- The PostgreSQL secret store itself
  ([S-001](../shield/S-001-shieldvault-pg-auth-parity-and-audit.md)).
- Starting PostgreSQL, Redis, or Temporal from `local up`.
- Light mode on more than one host, or with high availability.
- Changing ADR-0017 or what `local_mode` means for authentication.
- The combined release gate
  ([P-303](P-303-local-prod-parity-and-baseline-gate.md)).

---

## Tasks in this milestone

### task: core-run-mode-host-store-and-local-up-switch

```yaml
task_ref: core-run-mode-host-store-and-local-up-switch
target: "Add the per-service run_mode setting, the host file store that replaces Redis in light mode, the shared local start helper, the local up switch, and the written list of light-mode operational limits"
contract_revision: 1
depends_on:
  - P-103:core-targets-and-service-descriptions
  - P-302:provisioned-secrets-and-credentials
tags: [default]
scope:
  - packages/core/src/contextunity/core/run_mode.py
  - packages/core/src/contextunity/core/local_start.py
  - packages/core/src/contextunity/core/host_store/
  - packages/core/src/contextunity/core/config/paths.py
  - packages/core/src/contextunity/core/config/models.py
  - packages/core/src/contextunity/core/config/factory.py
  - packages/core/src/contextunity/core/security/backend_resolver.py
  - packages/core/src/contextunity/core/sdk/clients/_base.py
  - packages/core/tests/test_run_mode.py
  - packages/core/tests/test_local_start.py
  - packages/core/tests/test_host_store_same_behaviour.py
  - infrastructure/ansible/roles/cu_service/
  - infrastructure/ansible/tests/test_security_deployment.py
  - docker-compose.yml
  - .acdd/lint/rules.yaml
  - tests/contracts/test_run_mode_docs.py
  - docs/architecture/local-prod-parity.md
status: planned
invariants:
  - "INV-RUN-MODE-ADAPTERS-ONLY"
  - "INV-LOCAL-START-SERVICE-OWNED"
  - "INV-LOCAL-UP-SWITCH"
acceptance_criteria:
  - "GIVEN a service C0 configuration WHEN run_mode is read THEN it is light or full (light when unset in a local up start, required to be stated in a deployed configuration), and a configuration that contradicts it (for example light with a Temporal engine or a PostgreSQL address) fails closed with a typed ConfigurationError naming both keys."
  - "GIVEN the same request and token WHEN it is authorized under run_mode light and under run_mode full THEN the decision is identical (table-driven over the permission and tenant matrix); a deployed configuration with run_mode light starts with every production check in force."
  - "GIVEN the host file store and the Redis store WHEN the shared behaviour suite runs THEN the same test bodies pass on both for registration records, revocation lookups, and coordination locks; GIVEN a token that requires a revocation check in light mode WHEN it is verified THEN the check runs against the host store and is never skipped."
  - "GIVEN the shared local start helper WHEN a service local start module calls it with a bind address, port, state directory, run mode, and the addresses and token references of the services it uses THEN local_mode is set for that process only, the bind is loopback, state is placed under the configuration directory's state subtree with owner-only permissions, and calls to a remote service carry the token stored for that target and service; a non-loopback bind fails closed before any port is bound."
  - "GIVEN a configuration directory that does not state local up is allowed, or states it is forbidden WHEN the local start helper runs THEN it fails closed with a typed error naming the directory; GIVEN the rendered Ansible service configuration and the Compose service environment WHEN inspected THEN each states the prohibition, and neither restricts run_mode or the normal serve command."
  - "GIVEN the written list of light-mode operational limits WHEN the run-mode architecture page is checked THEN its table matches the Core list entry for entry."
  - "GIVEN a production module that reads local_mode to choose storage, engine, or coordination, or sets it outside a service local start module WHEN acdd lint --categories arch runs THEN the lint fails; the existing CLI-only local_mode rules stay until local-up-over-targets-as-child-processes removes the CLI activation module."
subtasks:
  - subtask_ref: run-mode-setting
    title: "Add the run_mode setting and its consistency validation, and rewrite the architecture page around light and full"
  - subtask_ref: host-file-store
    title: "Add the host file store behind the existing registration, revocation, and coordination contracts with one shared behaviour suite"
  - subtask_ref: local-start-helper-and-switch
    title: "Add the shared local start helper, the per-service token for remote services, the local up switch, and the deployed-template defaults"
```

### task: brain-local-start-and-light-full-suite

```yaml
task_ref: brain-local-start-and-light-full-suite
target: "Give Brain its own local start module and prove its SQLite and PostgreSQL stores have the same features with one suite"
contract_revision: 1
depends_on:
  - core-run-mode-host-store-and-local-up-switch
  - B-002:sqlite-runtime-and-search-parity
  - B-001:external-celledge-curation-and-local-embeddings
  - P-301:brain-inproc-harness-and-blackboard-unification
tags: [default]
scope:
  - services/brain/src/contextunity/brain/local.py
  - services/brain/src/contextunity/brain/service/local.py
  - services/brain/src/contextunity/brain/service/composition.py
  - services/brain/src/contextunity/brain/search_cells.py
  - services/brain/tests/test_local_start.py
  - services/brain/tests/test_storage_parity.py
  - services/brain/tests/test_backend_contract_parity.py
  - services/brain/tests/light_full/
  - tests/integration/brain/
  - docs/architecture/brain-service.md
status: planned
invariants:
  - "INV-RUN-MODE-SAME-FEATURES"
  - "INV-LOCAL-START-SERVICE-OWNED"
acceptance_criteria:
  - "GIVEN Brain's local start module WHEN started with run mode light THEN Brain serves its gRPC API on the loopback port, reports SERVING on the standard gRPC health service, keeps its SQLite store under the state directory, and exits cleanly on SIGTERM; with run mode full it uses the configured PostgreSQL."
  - "GIVEN a deployed configuration with run_mode light WHEN Brain starts through its normal serve command THEN it uses the same SQLite implementation the local start uses."
  - "GIVEN the light/full suite WHEN it runs THEN the same test bodies execute against the SQLite store and the PostgreSQL store through the handler seam and assert identical results, ordering, timestamp behaviour, tenant separation, and typed errors for every shared storage operation; store-specific test files for shared operations no longer exist."
  - "GIVEN a cross-tenant read or write WHEN it is attempted THEN both stores deny it with the same typed error, although one uses application checks and the other row-level security."
  - "GIVEN an optional capability that is not installed (vector extension, embedder) WHEN an operation needs it THEN both stores return the same typed unsupported or truthful skipped result."
  - "GIVEN a storage operation or Brain RPC without a case in the suite WHEN the suite's coverage check runs THEN it fails naming the operation."
```

### task: router-and-worker-local-start-and-light-full-suites

```yaml
task_ref: router-and-worker-local-start-and-light-full-suites
target: "Give Router and Worker their own local start modules, choose their storage, engine, and coordination by run_mode, and prove the same features in both modes"
contract_revision: 1
depends_on:
  - core-run-mode-host-store-and-local-up-switch
  - W-001:durable-workflow-run-record-and-huey-parity
  - W-001:worker-huey-cron-engine
  - P-301:router-inproc-harness-and-registration-builder
tags: [default]
scope:
  - services/router/src/contextunity/router/local.py
  - services/router/src/contextunity/router/service/local.py
  - services/router/src/contextunity/router/core/config/main.py
  - services/router/src/contextunity/router/cortex/memory/auto_extract_coordination.py
  - services/router/tests/unit/test_local_start.py
  - services/router/tests/light_full/
  - services/worker/src/contextunity/worker/local.py
  - services/worker/src/contextunity/worker/core/temporal_client.py
  - services/worker/tests/test_local_start.py
  - services/worker/tests/light_full/
  - tests/integration/router/
  - tests/integration/worker/
  - docs/architecture/router-architecture.md
  - docs/architecture/worker-temporal.md
status: planned
invariants:
  - "INV-RUN-MODE-SAME-FEATURES"
  - "INV-RUN-MODE-ADAPTERS-ONLY"
  - "INV-LOCAL-START-SERVICE-OWNED"
acceptance_criteria:
  - "GIVEN the Router or Worker local start module WHEN started THEN the service serves on loopback through the shared Core gRPC start path in the given run mode, reports SERVING on standard health, keeps state under the state directory, and exits cleanly on SIGTERM."
  - "GIVEN the Worker light/full suite WHEN it runs against the Huey engine and against the Temporal engine in Temporal's test environment THEN the same test bodies pass on both: a start is accepted once per workflow id and returns before the job runs, the run record goes through the same durable states and survives a restart, retry and cancellation behave the same, and registered schedules fire with the same cron, timezone, and overlap behaviour."
  - "GIVEN an engine that runs the job inline, loses a run across restart, refuses schedule registration, or reports completion without the effect WHEN the suite runs THEN it fails (mutation cases); the suite keeps Huey as the light engine."
  - "GIVEN the Router light/full suite WHEN it runs with the host file store and with Redis THEN the same registration, execution-admission, auto-extract, and consolidation bodies pass on both, registrations survive a restart in both, and memory auto-extraction runs in light mode instead of refusing."
  - "GIVEN a Router or Worker started by local up whose Brain is remote in the target WHEN it calls Brain THEN the call carries the operator's token for that target and service, and a call the token does not permit fails with the same typed permission error any client would get; nothing reports success."
  - "GIVEN Router and Worker production modules WHEN acdd lint --categories arch runs THEN none reads local_mode to choose storage, engine, or coordination."
subtasks:
  - subtask_ref: local-start-modules
    title: "Implement the Router and Worker local start modules over the shared helper and the Core gRPC start path"
  - subtask_ref: choose-by-run-mode
    title: "Select Router storage and coordination and the Worker engine by run_mode at start-up, removing local_mode checks from business code"
  - subtask_ref: light-full-suites
    title: "Add the Worker engine and Router light/full suites with mutation cases and a light run without a Temporal server"
```

### task: shield-and-forge-local-start-and-light-full-suites

```yaml
task_ref: shield-and-forge-local-start-and-light-full-suites
target: "Give Shield and Forge their own local start modules, remove behaviour that exists only for convenience, and prove the same features in both modes"
contract_revision: 1
depends_on:
  - core-run-mode-host-store-and-local-up-switch
  - S-003:secret-store-atomicity-and-admin-input
  - S-003:master-key-purpose-separation
  - S-001:pg-secret-store-and-project-scope
  - F-002:forge-serving-posture-and-tls-guard
tags: [default]
scope:
  - services/shield/src/contextunity/shield/local.py
  - services/shield/src/contextunity/shield/service/interceptors.py
  - services/shield/tests/test_local_start.py
  - services/shield/tests/light_full/
  - services/forge/src/contextunity/forge/local.py
  - services/forge/src/contextunity/forge/app.py
  - services/forge/src/contextunity/forge/dashboard/
  - services/forge/tests/test_local_start.py
  - services/forge/tests/light_full/
  - docs/architecture/shield-service.md
  - docs/architecture/forge-service.md
status: planned
invariants:
  - "INV-RUN-MODE-SAME-FEATURES"
  - "INV-LOCAL-START-SERVICE-OWNED"
acceptance_criteria:
  - "GIVEN Shield's local start module and a master key WHEN started THEN Shield serves its current RPCs on loopback with its secret and key stores under the state directory and reports SERVING; without a master key, or with the in-memory secret store, it exits non-zero before binding in both run modes."
  - "GIVEN the Shield light/full suite WHEN it runs over the SQLite and the PostgreSQL secret store THEN the same bodies assert identical authorization decisions and gRPC status codes for token, project-key, secret, policy, and trace-artifact RPCs."
  - "GIVEN Forge's local start module WHEN started THEN Forge serves HTTP on loopback, keeps its data under the state directory, and answers its health route; a non-loopback bind fails closed through the F-002 guard."
  - "GIVEN the Forge light/full suite WHEN it runs over a light and a full Brain THEN the same bodies assert identical routes, redirect, CSRF, session, and authorization behaviour, and Forge shows each service's run mode truthfully."
```

### task: local-up-over-targets-as-child-processes

```yaml
task_ref: local-up-over-targets-as-child-processes
target: "Rewrite local up to start the target's local services as separate processes from their own descriptions, with dependency checks, ordered readiness, and reverse shutdown, and delete the code that ran services inside the CLI"
contract_revision: 1
depends_on:
  - brain-local-start-and-light-full-suite
  - router-and-worker-local-start-and-light-full-suites
  - shield-and-forge-local-start-and-light-full-suites
  - P-103:cli-core-only-packaging
  - P-101:cli-safe-diagnostics
  - P-101:core-and-cli-dead-code-cleanup
tags: [default]
scope:
  - packages/cli/src/contextunity/cli/local/
  - packages/cli/src/contextunity/cli/main.py
  - packages/cli/src/contextunity/cli/watcher.py
  - packages/cli/src/contextunity/cli/commands/config.py
  - packages/cli/src/contextunity/cli/commands/local_auth.py
  - packages/cli/src/contextunity/cli/command_contract_registry_platform.py
  - packages/cli/tests/test_local_supervisor.py
  - packages/cli/tests/test_local_credentials_gate.py
  - packages/cli/tests/test_local_config_init.py
  - packages/cli/tests/test_local_systemd.py
  - tests/integration/cli/test_local_up_process.py
  - .acdd/lint/rules.yaml
  - docs/architecture/cli-architecture.md
  - docs/architecture/security-model.md
  - docs/environment.md
  - docs/reference/operator-auth.md
  - packages/cli/README.md
status: planned
invariants:
  - "INV-LOCAL-CHILD-PROCESS-ONLY"
  - "INV-LOCAL-UP-SWITCH"
acceptance_criteria:
  - "GIVEN local up for a target WHEN it starts THEN exactly the services the target marks local are started, each as its own process group from its service description, in the run mode of its target entry (light unless stated); the only-selection starts the named subset and changes nothing else."
  - "GIVEN a selected service that needs another service which is neither selected, already serving, nor remote in the target WHEN local up runs THEN it stops before starting anything and names the missing service; a service it can optionally use that is absent is reported as unavailable and the start continues."
  - "GIVEN a started service that uses a remote service WHEN local up runs THEN it passes that service's address and a reference to the operator's stored token for that target and service; with no stored token or an expired one the start stops before starting anything and names the login command."
  - "GIVEN a local service in full mode whose PostgreSQL, Redis, or Temporal address is not reachable WHEN local up runs THEN it stops before starting anything and names the address; local up never starts that infrastructure itself."
  - "GIVEN a process that exits during start, misses the bounded readiness deadline, or finds its port busy WHEN local up runs THEN the start fails non-zero, already started processes stop in reverse order, and no process local up did not start is signalled; a second local up for the same target and state directory is refused by a lock."
  - "GIVEN a configuration directory that does not allow local up WHEN local up runs THEN it refuses before starting anything with the same typed error the service start modules raise; local init records that local up is allowed and generates a Shield master key when a local Shield is selected, without replacing existing values."
  - "GIVEN each started process WHEN it writes output THEN a per-service log file under the state directory receives it, the console shows the P-101 secret-safe prefixed stream, and developer reload restarts only the affected processes."
  - "X2 closure (P-102 exclusion 1): GIVEN packages/cli WHEN acdd lint --categories arch runs THEN cli/local/ imports no service package, the cli/local/ exclusion and the CLI-only local_mode rules are replaced by the service-owned rule, INV-CLI-ISOLATION holds with zero exclusions, and activation.py, service_process.py, forge_process.py, the run-inside-the-CLI path, and the importlib configuration resets no longer exist."
subtasks:
  - subtask_ref: start-set-and-checks
    title: "Derive what to start and in which run mode from the target and service descriptions, and check needed services, tokens, and infrastructure addresses first"
  - subtask_ref: readiness-shutdown-and-lock
    title: "Add bounded health readiness, dependency-ordered start, reverse stop, port check, and the per-target lock"
  - subtask_ref: init-and-switch
    title: "Extend local init with the local up permission and the Shield master key; refuse local up where the permission is absent"
  - subtask_ref: delete-in-cli-composition-and-docs
    title: "Delete the CLI activation and process-wrapper modules, update the lint rules, and reconcile CLI, security, environment, and operator-auth docs"
  - subtask_ref: spawned-smoke
    title: "Add one spawned local up smoke over Brain and Router in a temporary configuration directory proving readiness, ordered shutdown, and no leftover processes"
```
