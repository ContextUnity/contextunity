---
name: docker-compose
description: "Use for every ContextUnity Docker or Compose command, including PATH T, service logs, live-network tests, and container image rebuilds."
---

# Docker & Compose Skill

Use this skill before starting, rebuilding, inspecting, or testing the Compose
stack. Run commands from the monorepo root (`contextunity/`). The canonical
topology is `docker-compose.yml`; Docker support scripts live in
`infrastructure/docker/`.

## Safety invariants

1. Never mount the checkout or `.venv` read-write into a test container.
   Docker UID mappings can turn host files into `nobody` ownership.
2. Use `bash infrastructure/docker/pytest-network.sh ...` only when the host
   cannot reach published Postgres ports (the test gate does this automatically).
   It mounts the checkout read-only and uses an immutable test image.
3. Do not inspect or print container environment variables: they can contain
   credentials. Use `docker compose config`, health checks, and narrowly scoped
   service logs instead.
4. Treat `docker compose down` as destructive to running topology. Do not run
   it unless the requested operation requires recreation.
5. Before a full verification gate that provisions PATH T, run `docker compose
   down --remove-orphans` without `-v`; let the gate create a fresh topology.

## PATH L vs PATH T

| Path | Use | Runtime |
|---|---|---|
| L | fast local CLI, unit/in-process tests, maintenance one-shots | SQLite / Huey; no Temporal process |
| T | production-like integration and worker durability proof | Compose Postgres / Redis / Temporal / service containers |

Do not claim PATH T evidence from a PATH L test, or the reverse. `docker-compose.yml`
is PATH T; `contextunity local ...` is PATH L.

## Day-to-day full test gate

**Do not** hand-export `BRAIN_TEST_DSN` for normal work. Use:

```bash
python3 scripts/test_gate.py pre-push
```

That is the full gate (unit/in-process + prod-like Compose PostgreSQL + Commerce).
Use [`TESTS.md`](../../../TESTS.md) for PATH L, PATH T, PostgreSQL, and E2E lane meaning.
This skill stays on Compose/stack operations only.

## Standard Compose commands

Validate configuration before starting services:

```bash
docker compose config --quiet
```

Start only infrastructure (gate does this automatically):

```bash
docker compose up -d postgres redis
```

Start the full PATH T topology:

```bash
docker compose up -d
docker compose ps
```

For project-aware Brain-to-Worker execution, including Shield session bootstrap,
mount the canonical project manifest through the checked-in override. The host
path must be absolute; the checkout and virtualenv remain unmounted:

```bash
CU_MANIFEST_PATH=/absolute/path/contextunity.project.yaml \
  docker compose -f docker-compose.yml \
    -f infrastructure/docker/compose.project-manifest.yml up -d brain worker
```

Brain and Worker read `services.shield.enabled` and `project.id` from that manifest.
Do not replace this with an auth-mode flag, project-id env, or credential file.

PATH T workflow evidence needs Temporal and Worker pollers:

```bash
docker compose up -d temporal brain worker router forge
docker compose ps
```

Service logs (not env dumps):

```bash
docker compose logs --tail=200 brain
docker compose logs --tail=200 worker
```

## Live-network pytest (fallback path)

Used only by explicit Docker-network workflows. Manual use:

```bash
bash infrastructure/docker/build-pytest-image.sh   # once / after uv.lock
bash infrastructure/docker/pytest-network.sh \
  tests/integration_inproc/ \
  services/brain/tests/ \
  -q --tb=line
```

The runner defaults `BRAIN_TEST_DSN` to
`postgresql://contextunity:contextunity_dev@cu-postgres:5432/contextunity`.

If host routing works, the ordinary host gate is enough — no manual DSN.

## Host networking troubleshooting

If containers are healthy but `127.0.0.1:5432` hangs, see the Tailscale notes in
`docker-compose.yml` (`tailscale set --exit-node-allow-lan-access=true`, then
recreate containers). The gate falls back to `pytest-network.sh` so tests still run.

## Embedding PATH T preflight

Embedding enrichment is fail-closed. Before enabling it, explicitly configure:

```bash
CU_BRAIN_EMBEDDING_ENRICHMENT_ENABLED=true
WORKER_EMBEDDING_ENRICHMENT_ENABLED=true
WORKER_TENANTS=<project-tenant>,_doc
CU_MANIFEST_PATH=/absolute/path/contextunity.project.yaml
```

The Brain embedder must also be a real, reachable provider with a vector
dimension matching `PGVECTOR_DIM`. Recreate only the affected services after
changing config:

```bash
CU_MANIFEST_PATH="$CU_MANIFEST_PATH" \
  docker compose -f docker-compose.yml \
    -f infrastructure/docker/compose.project-manifest.yml \
    up -d --force-recreate brain worker
```

These commands prepare a recipe; they do not constitute PATH T proof by themselves.

## Real-LLM auto-extract evidence

The CP-3 proof needs provider egress and a live Brain/Postgres boundary. Use the
checked-in runner after loading the gitignored root `.env`:

```bash
set -a && source .env && set +a
bash infrastructure/docker/run-real-llm-auto-extract-evidence.sh
```

The runner owns an isolated host-network pgvector/Brain topology, invokes the
immutable pytest image, and removes its temporary containers on exit. Override
`CU_EVIDENCE_POSTGRES_PORT` / `CU_EVIDENCE_BRAIN_PORT` only when the defaults
are occupied. Do not replace model/provider variables with literals in tests.
