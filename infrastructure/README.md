---
# Infrastructure

Deploy and run scripts for the ContextUnity monorepo. Replaces the previous top-level `deploy/` and `scripts/` (breaking change).

## Layout

- **pulumi/** — Proxmox LXC container provisioning (IaC). See [pulumi/README.md](pulumi/README.md)
- **ansible/** — Configuration management & service deployment. See [ansible/README.md](ansible/README.md)
- **scripts/** — Utility scripts: cert generation, local service startup, wheel builds
- **deploy/** — Docker Compose (legacy local dev)

## Ansible Ops

### Set Root Password

To interactively set the `root` password for all hosts (securely prompts for input):

```bash
cd infrastructure/ansible
uv run ansible-playbook -i inventory/hosts.yml playbooks/set_root_password.yml
```

## How infrastructure is started

All commands from repo root (or with `PROJECTS_ROOT` set if projects live elsewhere, e.g. `cu-projects`):

| Command | What runs |
|--------|------------|
| `./infrastructure/scripts/start_contextunity_services.sh **services**` | Shared services only: Brain (:50051), Router (:50050), Worker (:50052). No Docker, no project. |
| `./infrastructure/scripts/start_contextunity_services.sh **infrastructure** [project]` | Docker infra for one project (default `traverse`): PostgreSQL, Redis, Temporal. Does **not** start Brain/Router/Worker or contextunity.view. |
| `./infrastructure/scripts/start_contextunity_services.sh **all** [project]` | Services + infrastructure for that project. For `contextmed_report_analyst` starts a project-specific Brain. Use `START_FORGE=1` to also start ContextForge. |
| `./infrastructure/scripts/start_contextunity_services.sh **forge**` | ContextForge dashboard only (Starlette on :8300). Optional; not started by `all` unless `START_FORGE=1`. |
| `./infrastructure/scripts/start_contextunity_services.sh **view**` | Deprecated alias for `forge`. |
| `./infrastructure/scripts/start_contextunity_services.sh **status**` | Prints status (ports/processes) for Brain, Router, Worker, ContextForge, Redis, Temporal. |

**ContextForge with infrastructure:** run `START_FORGE=1 ./infrastructure/scripts/start_contextunity_services.sh all [project]` to start the dashboard together with services and infra.

## Quick start

From repo root:

```bash
# Start shared services (Brain, Router, Worker)
./infrastructure/scripts/start_contextunity_services.sh services

# Start infrastructure for a project (default: traverse). Set PROJECTS_ROOT if projects live elsewhere (e.g. cu-projects).
export PROJECTS_ROOT=/path/to/cu-projects  # optional
./infrastructure/scripts/start_contextunity_services.sh infrastructure traverse

# Start everything for a project (optionally with ContextForge)
./infrastructure/scripts/start_contextunity_services.sh all traverse
START_FORGE=1 ./infrastructure/scripts/start_contextunity_services.sh all traverse   # includes dashboard

# Status
./infrastructure/scripts/start_contextunity_services.sh status
```

Services run from `services/brain`, `services/router`, etc. Project dir is `$PROJECTS_ROOT/$PROJECT` (default `$REPO_ROOT/projects/$PROJECT`).

### Projects and gRPC

Application projects (e.g. in `cu-projects`) talk to Brain, Router, and Worker **only via gRPC** and env:

- Install **contextunity.core** (PyPI or local wheel); it provides `BrainClient`, `WorkerClient`, and gRPC stubs.
- Set in the project `.env` (or environment): `REDIS_URL` (e.g. `redis://localhost:6379`) and `REDIS_SECRET_KEY` (if encryption is enabled).
- Use the SDK clients. They will automatically discover the correct gRPC endpoints via Redis. You do **not** need to hardcode `CU_BRAIN_GRPC_URL`, `CU_ROUTER_GRPC_URL`, etc. unless you explicitly want to bypass auto-discovery.

The start script can write a project `.env` with these URLs when creating or updating project config.

**Configuration rule:** Project `.env` is **only** applied by this script (it `source`s the file before starting each process). Services must not load any project path `.env` themselves; they only load their own config (and optionally their own service `.env`). See AGENTS.md § Configuration.

### Build, mirror, and PyPI

- **Build wheels**: `./infrastructure/scripts/build-wheel.sh` (all packages) or `./infrastructure/scripts/build-wheel.sh router` (one service).
- **Publish to PyPI (local)**: `./infrastructure/scripts/publish-pypi.sh router` (requires twine and PyPI credentials). Use `--test` for Test PyPI.

Full release workflow: [docs/development/release.md](../docs/development/release.md).

**CI** (`.github/workflows/ci.yml`):

| Stage | Jobs | Trigger |
|-------|------|---------|
| Detect changes | `changes` | path filters per package; detects per-service release tags |
| Quality | `lint`, `typecheck` | Python/tooling changes **or** release tag push |
| Build & test | `build-*` per package | changed package **or** tagged release service |
| Integration | `integration` | after lint/typecheck + required builds succeed |
| Docs deploy | `deploy-docs` | `website/**` on push to `main` |
| Mirror | `mirror-contextcore`, `mirror-contextbrain`, `mirror-contextrouter`, `mirror-contextworker` | push to `main` after integration; **path-filtered commit message** per repo |
| PyPI publish | `publish-contextcore`, `publish-cli`, `publish-contextbrain`, `publish-contextrouter`, `publish-contextworker` | per-service tag (`contextrouter-v*`, etc.) after CI gate; creates GitHub Release in mirror repo |

**Release tags** (monorepo): `contextcore-v*`, `contextbrain-v*`, `contextrouter-v*`, `contextworker-v*`, `contextunity-cli-v*`. Tag version must match the package `pyproject.toml`. Example:

```bash
git tag -a contextrouter-v0.20.1 -m "fix(router): federated skip handling"
git push origin contextrouter-v0.20.1
```
