# Infrastructure

Deploy and run scripts for the ContextUnity monorepo.

## Layout

- **pulumi/** — Proxmox LXC container provisioning (IaC). See [pulumi/README.md](pulumi/README.md)
- **ansible/** — Configuration management & service deployment. See [ansible/README.md](ansible/README.md)
- **docker/** — Dockerfile helpers, Compose overrides, and test/live-gate scripts used with the root `docker-compose.yml`
- **scripts/** — Utility scripts: cert generation, local service startup, wheel builds, PyPI publishing
- **.env.services.example** — Local `.env` fallback block for service processes

The prod-like Compose stack (PATH T) is the root [`docker-compose.yml`](../docker-compose.yml);
the CLI local stack (PATH L) is `contextunity local up`. See
[deployment.md](deployment.md) and the [environment reference](../docs/environment.md).

## Ansible Ops

### Set Root Password

To interactively set the `root` password for all hosts (securely prompts for input):

```bash
cd infrastructure/ansible
uv run ansible-playbook -i inventory/hosts.yml playbooks/set_root_password.yml
```

## How infrastructure is started

All commands run from the repository root. Project directories resolve to
`$PROJECTS_ROOT/<project>`; `PROJECTS_ROOT` defaults to `$HOME/Projects/cu-projects`.

| Command | What runs |
|---------|-----------|
| `./infrastructure/scripts/start_contextunity_services.sh services` | Shared services only: Brain (:50051), Router (:50050), Worker (:50052). No Docker, no project. |
| `./infrastructure/scripts/start_contextunity_services.sh infrastructure [project]` | Docker infra for one project (default project name `traverse`): PostgreSQL, Redis, Temporal. Does **not** start Brain/Router/Worker or ContextForge. |
| `./infrastructure/scripts/start_contextunity_services.sh all [project]` | Services + infrastructure for that project. Use `START_FORGE=1` to also start ContextForge. |
| `./infrastructure/scripts/start_contextunity_services.sh forge` | ContextForge dashboard only (Starlette on :8300). Optional; not started by `all` unless `START_FORGE=1`. |
| `./infrastructure/scripts/start_contextunity_services.sh view` | Deprecated alias for `forge`. |
| `./infrastructure/scripts/start_contextunity_services.sh status` | Prints status (ports/processes) for Brain, Router, Worker, ContextForge, Redis, Temporal. |

## Quick start

From repo root:

```bash
# Start shared services (Brain, Router, Worker)
./infrastructure/scripts/start_contextunity_services.sh services

# Start infrastructure for a project. Set PROJECTS_ROOT if projects live elsewhere.
export PROJECTS_ROOT=/path/to/projects  # optional
./infrastructure/scripts/start_contextunity_services.sh infrastructure <project>

# Start everything for a project (optionally with ContextForge)
./infrastructure/scripts/start_contextunity_services.sh all <project>
START_FORGE=1 ./infrastructure/scripts/start_contextunity_services.sh all <project>   # includes dashboard

# Status
./infrastructure/scripts/start_contextunity_services.sh status
```

Services run from `services/brain`, `services/router`, etc.

### Projects and gRPC

Application projects talk to Brain, Router, and Worker **only via gRPC** and env:

- Install `contextunity-core` (PyPI or local wheel); it provides `BrainClient`, `WorkerClient`, and gRPC stubs.
- Set `CU_ROUTER_GRPC_URL`, `CU_BRAIN_GRPC_URL`, `CU_WORKER_GRPC_URL`, and
  `CU_SHIELD_GRPC_URL` for remote deployments; unset values fall back to the
  `localhost` defaults listed in the [environment reference](../docs/environment.md).

The start script can write a project `.env` with these URLs when creating or updating project config.

**Configuration rule:** This script applies the project `.env` (it `source`s the file before starting each process). Service config loading also reads the nearest `.env` from the working directory or its parents without overriding already-set variables ([`load_dotenv_chain`](../packages/core/src/contextunity/core/config/env.py)).

### Build, mirror, and PyPI

- **Build wheels**: `./infrastructure/scripts/build-wheel.sh` (all packages) or `./infrastructure/scripts/build-wheel.sh router` (one package).
- **Publish to PyPI (local)**: `./infrastructure/scripts/publish-pypi.sh <name>` (requires twine and PyPI credentials). Use `--test` for Test PyPI.

Full release workflow: [docs/development/release.md](../docs/development/release.md).

**CI** (`.github/workflows/ci.yml`):

| Stage | Jobs | Trigger |
|-------|------|---------|
| Detect changes | `changes` | Path filters per package; detects a `v*` release tag |
| Quality | `lint`, `typecheck` | Python/tooling changes **or** release tag push |
| Build & test | `build-*` per package, `build-tooling-tests` | Changed package **or** release tag |
| Integration | `integration`: the root suites, with Brain on a live PostgreSQL | After lint and typecheck succeed and no package build fails, when a package or `tests/` changed, or on a release tag |
| Release | `publish-release` | `v*` tag push after lint, typecheck, and integration succeed: verifies the tag matches every `pyproject.toml`, builds all workspace packages, publishes with `uv publish`, and creates a GitHub Release |

`.github/workflows/website.yml` builds `website/` and deploys it to GitHub Pages
when `website/**`, `docs/**`, `README.md`, or `TESTS.md` change on `main`.

**Release tags** are lockstep: one annotated `vX.Y.Z` tag releases every
workspace package at the same version:

```bash
git tag -a v0.6.0 -m "Release v0.6.0"
git push origin v0.6.0
```

### Systemd Credentials (Production)

In production, critical secrets can be encrypted via `systemd-creds`. Services resolve config secrets through `read_credential()` in `contextunity.core.config`, which reads `$CREDENTIALS_DIRECTORY/<name>` first and then falls back to the matching upper-case env var. The Ansible `cu_service` role installs each service's credentials with `LoadCredentialEncrypted`.
