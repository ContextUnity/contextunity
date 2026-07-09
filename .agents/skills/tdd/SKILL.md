---
name: tdd
description: "Use this skill to execute the Red-Green-Refactor loop and run targeted or full test suites, including pre-push gates and live Postgres (BRAIN_TEST_DSN) via Docker Compose."
---

# TDD & Test Refactoring Skill (Procedural Workflow)

Use this skill whenever you write or modify tests or application logic, or when running local/live test gates. Ensure test design conforms to the guidelines in [testing-standards.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/testing-standards.md).

## Steps

1. **Red Phase (Write Failing Test)**:
   - Identify the target behavior.
   - Write a unit test exercising this behavior.
   - Run the test to confirm it fails:
     ```bash
     uv run pytest <path_to_test_file>
     ```

2. **Green Phase (Make Test Pass)**:
   - Implement the minimal amount of code needed to make the test pass.
   - Run the test to verify it passes.

3. **Refactor Phase (Clean Up)**:
   - Refactor the implementation and the test code for clarity, modularity, and line limits.
   - Standardize docstrings of all new or modified functions and classes using the [docstring-standardization](file:///home/oleksii/ContextUnity/contextunity/.agents/skills/docstring-standardization/SKILL.md) skill.
   - Confirm all tests remain green.

4. **Verify Behavior Suite**:
   - Run tests starting from the fastest, most targeted scope to the full suite:
     ```bash
     # 1. Run only recently changed files:
     uv run pytest --picked

     # 2. Run the specific service tests:
     uv run pytest <service_dir>/tests/

     # 3. Verify architecture conformance:
     uv run pytest tests/test_architecture_conformance.py
     ```

## Local gates (no live infra)

Default unit/in-process gate from monorepo root (`contextunity/`):

```bash
./scripts/hooks/pre-push
# equivalent:
uv run --all-packages pytest tests/ packages/*/tests/ services/*/tests/ -q --tb=line --strict-markers
```

Commerce Django contract guards are a separate step in `pre-push` (`extensions/commerce`).

~39 tests **skip** unless `BRAIN_TEST_DSN` is set (or `POSTGRES_DSN` for admin parity). They cover live Postgres parity, RLS, docs ingest, synapse benchmarks, forge admin search — not unit coverage.

## Live Postgres (`BRAIN_TEST_DSN`) via Docker Compose

1. Start infra from monorepo root:

```bash
docker compose up -d postgres redis   # cu-postgres, cu-redis
```

2. Preferred DSN (compose network hostname):

```text
postgresql://contextunity:contextunity_dev@cu-postgres:5432/contextunity
```

Defaults match `docker-compose.yml` (`POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB`).

3. **Host `127.0.0.1:5432` often hangs** with Tailscale (bridge/LAN filtering). See troubleshooting in `docker-compose.yml` (`tailscale set --exit-node-allow-lan-access=true`, then recreate containers). When host→published-port is broken, run pytest **on network `contextunity_default`** mounting the host venv:

```bash
REPO="$(pwd)"   # contextunity monorepo root
docker run --rm --network contextunity_default \
  -v "$REPO:$REPO" \
  -v "$HOME/.local/share/uv:$HOME/.local/share/uv" \
  -e BRAIN_TEST_DSN="postgresql://contextunity:contextunity_dev@cu-postgres:5432/contextunity" \
  -e POSTGRES_DSN="postgresql://contextunity:contextunity_dev@cu-postgres:5432/contextunity" \
  -e HOME="$HOME" \
  -w "$REPO" \
  python:3.13-slim \
  "$REPO/.venv/bin/python3" -m pytest \
  tests/integration_inproc/ \
  services/brain/tests/ \
  services/forge/tests/ \
  -q --tb=line
```

If host networking works after the Tailscale fix:

```bash
export BRAIN_TEST_DSN="postgresql://contextunity:contextunity_dev@127.0.0.1:5432/contextunity"
uv run --all-packages pytest tests/ packages/*/tests/ services/*/tests/ -q --tb=line --strict-markers
```

Further repro context: `planner/roadmap/phase-01/tasks/rls-tenant-isolation-proof.md` (Reproducibility note).
