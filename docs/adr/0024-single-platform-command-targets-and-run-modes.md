---
title: "ADR-0024: `contextunity` as the Control Centre Over Installed Services, Named Targets, and Light/Full Run Modes"
doc_type: adr
status: proposed
date: 2026-12-03
---

# ADR-0024: `contextunity` as the Control Centre Over Installed Services, Named Targets, and Light/Full Run Modes

## Status

Proposed. Delivery is planned in
[P-103](../specs/platform/P-103-contextunity-control-centre-service-commands-and-targets.md) and
[P-104](../specs/platform/P-104-service-owned-local-start-run-modes-and-launch-lock.md).

This ADR replaces an earlier local-mode proposal (each service starts on
loopback under a CLI supervisor), which was rejected before acceptance because
it only allowed a closed loopback stack. What that proposal got right is kept
in §4.

## Context

Four problems, all visible in today's code:

1. **The CLI cannot be installed without the whole platform.**
   `contextunity-cli` hard-depends on Brain, Router, Worker, Forge, and the
   Brain embedding extras. A VPS that runs only Brain cannot use it sensibly.
   Each service has its own command (`contextbrain`, `contextrouter`,
   `contextworker`, `contextshield`, `contextunity-forge`, `contextunity-core`),
   but `contextunity` does not show those commands, so the "control centre"
   and the service commands are two unrelated worlds.
2. **`contextunity local up` runs services inside the CLI.** The CLI imports
   service internals, flips `local_mode` on their configuration, and resets
   their configuration by module name
   ([`LocalSupervisor`](../../packages/cli/src/contextunity/cli/local/supervisor.py),
   [`activate_local_service_config`](../../packages/cli/src/contextunity/cli/local/activation.py)).
   A service cannot be started this way on its own.
3. **"Where is the service and which token do I send" is answered three
   different ways.** [`CLIClient`](../../packages/cli/src/contextunity/cli/client.py)
   reads `--url`, config, and a profile;
   [`LocalTuiTargetResolver`](../../packages/cli/src/contextunity/cli/local/tui_target.py)
   accepts loopback only; 23 commands default to a profile name that login
   never writes (audit `K10`); a `.env` in the working directory can send a
   stored token to another host (audit `K4`).
4. **The no-infrastructure way of running lacks features.** Brain on
   [`SqliteBrainStore`](../../services/brain/src/contextunity/brain/storage/sqlite/store.py)
   returns different search results than PostgreSQL (audit `B4`, `B10`,
   `B11`); the Huey Worker engine runs jobs inline, is not idempotent, and
   refuses schedules (audit `W4`); Router refuses memory auto-extraction
   without Redis. The single `local_mode` flag hides these as "it is local".

Requirements from the operator:

1. One CLI for the whole platform that also manages a single installed
   service. It works with whatever is installed on the host.
2. `local up` starts the services you need, or only some of them, and they
   work together with services running elsewhere (for example a Router on a
   laptop against a Brain on a VPS).
3. Two permanent run modes: light (SQLite, Huey, no external infrastructure)
   and full (PostgreSQL, Temporal, Redis). Same features in both.
4. A service started on a laptop must not be able to damage a production
   service.
5. Simple: no new security subsystem.

## Decision

### 1. Service commands stay; `contextunity` is the control centre

Two kinds of command, each with a clear job:

| Command | Comes from | Job |
|---|---|---|
| `contextbrain`, `contextrouter`, `contextworker`, `contextshield`, `contextunity-forge`, `contextunity-core` | The service's own package | Manage that one service. This is what you use on a host where the CLI package is not installed. These commands stay permanently |
| `contextunity` | `contextunity-cli` only | Control centre for all services: `local up`, `status`, `tui`, `target`, `auth`, `memory`, `agent`, `tenant`, `debug`, … plus the commands of every installed service |

What you get per install:

| Installed | Available |
|---|---|
| `contextunity-brain` only | `contextbrain serve`, `contextbrain …` |
| `contextunity-cli` only | `contextunity` with its own commands, working against any target; no services started here |
| `contextunity-cli` + `contextunity-brain` | The above, plus `contextunity brain …`, which is exactly `contextbrain …` |
| `contextunity-cli[local]` | The CLI plus all five services: the full stack on one machine |

How it works:

- **Each service defines its commands once.** A service has one command
  object. Its own console script runs it, and the service publishes the same
  object under the `contextunity.commands` entry-point group. `contextunity`
  mounts every published object as a group named after the service. So
  `contextunity brain serve` and `contextbrain serve` run the same code with
  the same options; nothing is defined twice.

  ```text
  $ contextbrain --help            # Brain package alone
  $ contextunity brain --help      # same commands, when the CLI is also installed
  ```

- **`contextunity` loads a service's commands only when asked.** Listing the
  groups reads package metadata; a service's code is imported when one of its
  commands runs. A service that is not installed is simply not listed, and
  asking for it names the package that provides it.
- **`contextunity-cli` depends on Core only.** It no longer depends on any
  service. The TUI is the `[tui]` extra. The `[local]` extra installs all five
  services, the Brain embedding and vector extras, the TUI, and the reload
  watcher. The CLI's own source never imports a service package, so the
  isolation rule of [P-102](../specs/platform/archive/P-102-cli-operator-credential-hardening.md)
  holds with no exclusions.
- **Each package that ships commands declares its own command-line library.**
  Worker and Shield get theirs through Core today.
  [P-205](../specs/platform/P-205-lightweight-sdk-packaging-and-lazy-imports.md)
  makes `typer` and `rich` optional in Core, so those two services state the
  dependency themselves.

*Why this shape.* The operator's requirement is "works with what is
installed": a service alone is manageable through its own command, and the
control centre shows whatever is there. Entry points give that with no list of
services to maintain. *Cost.* The groups under `contextunity` differ between
hosts, so its help must say clearly what is installed and what is not.

### 2. Targets: where each service is

A **target** is a named entry in `contextunity.yml` that says, for each of the
five services, where it is. It is the only thing an operator selects.

```yaml
# ~/.contextunity/contextunity.yml
cli:
  default_target: local
targets:
  staging:
    router: {place: local}                      # `local up` starts it here
    worker: {place: local, run_mode: light}
    brain:  {place: remote, endpoint: "brain.example.net:443"}
    shield: {place: remote, endpoint: "shield.example.net:443"}
    forge:  {place: absent}
```

| `place` | Meaning |
|---|---|
| `local` | `contextunity local up` starts this service on this machine. `run_mode` is `light` unless stated |
| `remote` | The service already runs somewhere (another host, or a Compose stack on this one). The target stores its address; the token comes from `contextunity auth login` |
| `absent` | Not part of this setup. Commands that need it say so; nothing falls back to a default address |

- The built-in target `local` needs no configuration: every installed service
  is `local` in light mode, the rest are `absent`.
- The active target is `--target`, then `CU_TARGET`, then `cli.default_target`,
  then `local`.
- **Existing credential and target-binding mechanisms apply unchanged.**
  `K4` and `K10` are already closed by
  [P-102](../specs/platform/archive/P-102-cli-operator-credential-hardening.md)
  (`credentials.json` profiles, `auth login`, `resolve_profile`, and
  `operator_policy` endpoint / `.env` provenance checks). Targets only replace
  separate `--url` flags as the single source of service addresses; no new
  per-target/per-service token format is introduced.
- **Everything reads the same target.** Commands build their clients from it.
  `contextunity status` lists each service with its place, run mode, and
  health. The TUI shows the same services, with logs for the `local` ones.
- `contextunity local up` starts the `local` services of the target.
  `--only brain,router` starts fewer and changes nothing else. If a started
  service needs another one that is neither started, already running, nor
  `remote` in the target, `local up` stops and names it.
- **A service started by `local up` reaches a `remote` service with the token
  the operator logged in with for that target.** Nothing else is involved.

*Why.* One concept replaces three resolvers, and a mixed setup becomes a few
lines of configuration. *Cost.* Reaching a new address means adding a target
first.

### 3. Run modes: `light` and `full`

Every service has one setting that decides what it runs on:

```yaml
# brain.yml (or the brain: section of contextunity.yml)
run_mode: light     # SQLite, no external infrastructure
# run_mode: full    # PostgreSQL
```

| Service | `light` | `full` |
|---|---|---|
| Brain | SQLite with sqlite-vec | PostgreSQL with pgvector and row-level security |
| Worker | Huey over SQLite | Temporal |
| Router | Registrations, checkpoints, and coordination in a file store on the host | The same in Redis |
| Shield | SQLite secret store | PostgreSQL secret store ([S-001](../specs/shield/S-001-shieldvault-pg-auth-parity-and-audit.md)) |
| Forge | Nothing of its own | Nothing of its own |

Rules:

- **Both modes are permanent and supported.** SQLite and Huey stay.
- **Light mode is a real way to run a small installation**, not only a laptop
  convenience: one VPS, one copy of each service, started with
  `contextbrain serve` and `run_mode: light`, with exactly the same
  authentication and authorization as full mode.
- **Same features in both modes.** Every capability returns the same results,
  the same errors, and has the same effects in light and in full. A feature
  that works in one mode and is missing, refused, or faked in the other is a
  bug.
- **One test suite per service proves it.** The same test bodies run against
  the light and the full implementation. A capability with no test in the
  suite fails the suite.
- **The only allowed differences are operational limits, and they are written
  down:** light mode is one host, one copy of each service, no horizontal
  scaling, no high availability, and its data is as durable as that host's
  disk.
- **Light mode replaces Redis; it does not skip what Redis was for.** Token
  revocation, Router registrations, and coordination use a file store on the
  host with the same behaviour. A check that full mode performs is performed
  in light mode.
- `run_mode` only chooses storage, engine, and coordination. It never changes
  who is allowed to do what.

What light mode must gain to get there:

| Service | Work | Owner |
|---|---|---|
| Brain | Same search results and ordering, typed timestamp comparison, per-tenant vector search, non-blocking I/O (`B4`, `B10`, `B11`) | [B-002](../specs/brain/B-002-brain-storage-and-handler-hardening.md) fixes them; P-104 adds the suite that keeps them fixed |
| Worker | Huey as a real queue: start once per workflow id, return before the job runs, keep a durable run record, run schedules with the same cron, timezone, and overlap rules (`W4`) | [W-001](../specs/worker/W-001-worker-actors-registry-and-dual-runtime-parity.md) does the work; P-104 adds the suite it must pass against Huey and Temporal |
| Router | Memory auto-extraction and registrations that survive a restart, without Redis | P-104 |
| Shield | A master key is always required; revocation is checked in light mode instead of skipped | P-104 |

**What happens to `local_mode`.** Today the flag means two things. Its
infrastructure meaning (SQLite, Huey, no Redis) moves to `run_mode`. Its
authentication meaning stays exactly as
[ADR-0017](0017-auth-runtime-postures-and-signed-project-binding.md) defines
it: a service started by `contextunity local up` uses the `CU_PLATFORM_SECRET`
that `local init` generated. The only change is who sets it: the service's own
start command (§4) instead of the CLI reaching into the service.

Worker's existing names map directly: `PATH L` is light and `PATH T` is full.
[P-303](../specs/platform/P-303-local-prod-parity-and-baseline-gate.md) remains
the combined release gate, now read as light against full.

*Why.* "Same features, proven by one suite" is something a test can check, and
it makes light mode a product. *Cost.* Every storage, engine, or coordination
change runs against both implementations, and every new feature is built for
both modes before it ships.

### 4. Each service starts itself; the CLI only supervises

Kept from the rejected proposal:

- Each service has its own start command for `local up`. The CLI runs it as a
  separate process and never imports the service.
- Services started this way use the same gRPC start path and the same health
  service as in production.
- `local up` waits until a service is healthy before starting the ones that
  need it, stops them in reverse order, signals only processes it started,
  refuses a busy port, and writes one log file per service.
- Local state (SQLite files, logs, lock) lives under the operator's
  configuration directory, never relative to the working directory.
- There is no "run inside the CLI" mode. Composing a service inside a test
  process stays for tests only.

Changed:

- The rejected proposal required every other service to be on loopback. Here a
  started service may use a `remote` service from the target (§2).
- The CLI learns how to start a service from the service's own small
  description (name, port, health check, start command, which services it
  needs), published as a second entry point, `contextunity.services`. There is
  no table of services inside the CLI.

### 5. `local up` is off unless `local init` turned it on

`contextunity local up` and the per-service start commands it uses refuse to
run unless the configuration directory says they may:

```yaml
# written by `contextunity local init` into the directory it creates
local_up: allowed
```

```yaml
# rendered by the Ansible and Compose templates on deployed hosts
local_up: forbidden
```

A directory with no statement counts as forbidden. This keeps someone from
starting a second, throwaway copy of a service next to the real one on a
production host. It does not restrict `run_mode`, and it does not affect
`contextbrain serve`.

### 6. Laptop services and production: existing controls only

No new credential type, no new identity, no new checks on the production side.
A service on a laptop that talks to a service on a VPS is an ordinary client
with an ordinary token. **What it may read or write, and for which tenants, is
what the operator put in that token** when it was issued by Shield (or by the
deployment's own `CU_PLATFORM_SECRET` where Shield is off). Production with
Shield already rejects a token minted on a laptop: it accepts only
Shield-issued sessions and never falls back to another check (ADR-0017).

What already covers each way a laptop could hurt production:

| Risk | Existing control |
|---|---|
| A laptop service registers itself in production service discovery, or reads it | Discovery lives in the production Redis. The Redis address and password are not on the laptop ([P-302](../specs/platform/archive/P-302-deployment-infrastructure-hardening.md) requires authenticated Redis). A started service uses the addresses in the target |
| A laptop Router or project registers, replaces, or deletes a project on the production Router | Registration needs a token whose signed project binding matches the project, plus the registration permission ([R-104](../specs/router/R-104-router-runtime-hardening.md)). A token without them is refused |
| A laptop Worker schedules or starts jobs in production | Schedules need `worker:schedule`, starts need `worker:execute`, both limited to the token's tenants. The Temporal address and certificates are not on the laptop |
| A laptop service writes to the production Brain | Writes need `brain:write` for a tenant listed in the token; PostgreSQL row-level security enforces the tenant again ([B-002](../specs/brain/B-002-brain-storage-and-handler-hardening.md)). A read-only token cannot write |
| Someone runs Brain migrations against production from a laptop | Migrations need the database address and password, which exist only on the database host |
| A token minted on a laptop is accepted by production | It is signed with the laptop's own `CU_PLATFORM_SECRET`, which `local init` generates. Production verifies with its own key and rejects it |
| A laptop service reads production secrets from Shield | Secret reads need `shield:secrets:read` and pass Shield's project, path, tenant, and node checks ([S-001](../specs/shield/S-001-shieldvault-pg-auth-parity-and-audit.md)). Writes need `shield:secrets:write` |
| A token given to a laptop must be withdrawn | Shield-issued tokens expire and can be revoked; production checks its own revocation list |
| A stored token is sent to the wrong host | Tokens are tied to one target and one service (§2) |
| A valid token sends far too many requests | Router runs are bounded by the run budget (R-104) and Brain has a read bulkhead, but there is no request limit per token. This gap is owned by [P-005](../specs/platform/P-005-per-token-request-limit.md), a separate milestone outside this design |

**Production without Shield.** There, every holder of `CU_PLATFORM_SECRET` can
mint any token (ADR-0017 states this). The rule until a proper mechanism
exists: **copy a token to the laptop, never the platform secret.** Issuing
scoped tokens for this case needs a separate authorization mechanism that is
planned but not for now; the gap is recorded as
[BKL-CORE-015](../specs/backlog/core/scoped-operator-tokens-without-shield.md)
and is not designed here.

**Moving data from a local Brain to a remote Brain.** In a target with a local
Brain and a remote Router, the remote Router keeps using its own Brain; it
never calls the laptop. To move what was built locally, use the existing Brain
API with a token that may write to the destination tenant: read from the local
target, write to the remote one. A convenience command for this is a possible
later addition and is recorded as backlog item
[BKL-BRAIN-010](../specs/backlog/brain/memory-copy-between-targets-command.md);
it is not part of this design.

### 7. Order of work

Two milestones, each usable on its own:

1. **P-103 — control centre, service commands, targets.** Every service
   publishes its one command object and a small description of itself;
   `contextunity` mounts the installed ones. Commands, `status`, and the TUI
   read targets. The CLI stops depending on services; `[local]` installs them.
   `local up` still works as today for a full install.
2. **P-104 — services start themselves, light/full, the `local up` switch.**
   `run_mode` replaces the infrastructure meaning of `local_mode`. Each service
   gets its own start command and its light/full test suite. `local up` is
   rewritten to start separate processes from the target, including services
   that use a `remote` one. The code that ran services inside the CLI is
   deleted.

Effect on existing plans:

- **P-102 `X2` exclusions.** The Router model-catalog import closes in P-103
  (the command moves into Router's own group). The `cli/local/` exclusion
  closes in P-104. After that the CLI isolation rule has no exclusions.
- **The rejected local-mode proposal** is superseded; its milestone number is
  reused by P-103.
- **W-001** brings Huey to the same behaviour as Temporal. Huey is not
  replaced or removed. P-104 adds the suite W-001's result must pass.
- **P-205** keeps the SDK split and the umbrella package. Its plan to make
  `typer` and `rich` optional in Core is compatible: every package that ships
  commands declares the library itself. Its `[local]` extra forwards to
  `contextunity-cli[local]`.
- **P-005** (per-token request limit) and **BKL-CORE-015** (scoped tokens
  without Shield) are separate from this design.
- **B-301, B-501, B-502** (backup, shareable packages, SQLite/PostgreSQL
  migration) are unchanged.

## Comparison

| | Current | Rejected loopback proposal | This design |
|---|---|---|---|
| Complexity | Service commands invisible to `contextunity`; services run inside the CLI; three ways to find a service; one flag with two meanings | One process per service; a service table inside the CLI; the rest unchanged | Service commands defined once and shown under `contextunity`; one process per service; one target; one `run_mode` setting |
| Install footprint | The CLI pulls four services and ML libraries everywhere | Same | A service alone gives its own commands; the CLI needs only Core; `[local]` installs everything |
| Mixed setups (laptop + VPS) | Only for CLI commands, through `--url` | Forbidden | A few lines in a target; started services use `remote` ones |
| Production safety | Not described | By isolation only | Existing tokens, tenants, project binding, and infrastructure credentials, listed per risk; `local up` off by default on deployed hosts |
| Light versus full | Light lacks features | Unchanged | Same features, one suite per service, written operational limits |
| Migration cost | — | One milestone, five tasks | Two milestones, ten tasks |

## Alternatives considered

### A separate credential type and production-side checks for laptop services

Rejected by the operator as unnecessary machinery. Tokens already carry
permissions, tenants, and project binding, and production with Shield already
rejects locally minted tokens.

### The CLI always bundles all services

Rejected. It installs Router, Worker, Forge, and ML libraries on a host that
runs only Brain, and it keeps the CLI importing service internals.

### Put the `contextunity` command into Core, or replace the service commands with it

Rejected by the operator. `contextunity` is the explicit control centre and
belongs to the CLI package; each service keeps its own command as its
management surface when the CLI is not installed.

### Keep the loopback-only stack

Rejected. It forbids a laptop Router against a VPS Brain.

### Replace Huey, or require Temporal and PostgreSQL everywhere

Rejected. Light mode is permanent and has no external infrastructure.

### A table of services inside the CLI

Rejected. The CLI would need a release for every service change and could not
offer service-owned commands without importing them.

## Consequences

- Service commands keep working unchanged; `contextunity` shows the commands
  of whatever is installed beside its own.
- A single service can be started alone, and a partial stack on a laptop can
  work with services on a VPS using ordinary tokens.
- Light mode is a supported way to run a small installation, and every new
  feature ships in both modes.
- Scripts that pass `--profile` or `--url` to `contextunity` change. Deployment
  files that call the service commands do not.
- Deployed hosts state `local_up: forbidden`; an existing laptop setup runs
  `contextunity local init` once to record `local_up: allowed`.

## Non-goals

- Deploying or supervising services on other hosts; `infrastructure/` keeps
  Ansible and Compose.
- Starting PostgreSQL, Redis, or Temporal from `local up`.
- Light mode on more than one host, or with high availability.
- New token types, new identities, or new production-side checks.
- A data-copy command between Brains (backlog), backup (B-301), packages
  (B-501), and database migration (B-502).
- Changing ADR-0017.
