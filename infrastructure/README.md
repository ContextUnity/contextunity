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
| `./infrastructure/scripts/start_contextunity_services.sh **all** [project]` | Services + infrastructure for that project. For `contextmed_report_analyst` starts a project-specific Brain. Use `START_VIEW=1` to also start contextunity.view. |
| `./infrastructure/scripts/start_contextunity_services.sh **view**` | contextunity.view dashboard only (Django on :8000). Optional; not started by `all` unless `START_VIEW=1`. |
| `./infrastructure/scripts/start_contextunity_services.sh **status**` | Prints status (ports/processes) for Brain, Router, Worker, contextunity.view, Redis, Temporal. |

**contextunity.view with infrastructure:** run `START_VIEW=1 ./infrastructure/scripts/start_contextunity_services.sh all [project]` to start the dashboard together with services and infra.

## Quick start

From repo root:

```bash
# Start shared services (Brain, Router, Worker)
./infrastructure/scripts/start_contextunity_services.sh services

# Start infrastructure for a project (default: traverse). Set PROJECTS_ROOT if projects live elsewhere (e.g. cu-projects).
export PROJECTS_ROOT=/path/to/cu-projects  # optional
./infrastructure/scripts/start_contextunity_services.sh infrastructure traverse

# Start everything for a project (optionally with contextunity.view)
./infrastructure/scripts/start_contextunity_services.sh all traverse
START_VIEW=1 ./infrastructure/scripts/start_contextunity_services.sh all traverse   # includes dashboard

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

### Build and PyPI

- **Build wheels**: `./infrastructure/scripts/build-wheel.sh` (all packages) or `./infrastructure/scripts/build-wheel.sh contextunity.router` (one package).
- **Publish to PyPI**: `./infrastructure/scripts/publish-pypi.sh contextunity.router` (requires twine and PyPI credentials). Use `--test` for Test PyPI.

CI: `.github/workflows/build.yml` runs tests and build per package; `.github/workflows/publish-pypi.yml` publishes to PyPI on release (set `PYPI_API_TOKEN` in repo secrets).
