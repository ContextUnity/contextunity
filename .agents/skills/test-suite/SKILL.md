---
name: test-suite
description: "Canonical map of ContextUnity test lanes (unit, PATH L CLI local, PATH T/prod-like Postgres, full gate, compose E2E). Use for full suite, pre-push, pre-commit live prep, or any question about how tests are organized and run."
---

# Test suite skill — lanes, gates, and how to run them

**Read this skill** before claiming a full suite green, running pre-push, wiring CI/hooks, or explaining PATH L vs Postgres proof.

**Split of ownership:** `tdd` = Red-Green-Refactor + verification during coding (including full gate as step 5). **This skill** = suite topology, PATH L / Postgres / E2E vocabulary, hooks env, honest green claims.

Contract design for individual tests: [testing-standards.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/testing-standards.md).
Placement parity (same public API, different backends): [local-prod-parity.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/local-prod-parity.md).
Compose ops only: [docker-compose](../docker-compose/SKILL.md).

---

## 1. Vocabulary (do not blur these)

| Term | Means | Not |
|------|--------|-----|
| **Unit / inproc** | Fast tests: fakes, SQLite, ephemeral gRPC on `localhost:0`, no Docker required | “Local product env” |
| **PATH L / Local CLI** | Developer posture started by **`contextunity local up`** (LocalSupervisor): SQLite-vec Brain, Huey Worker, no Temporal process | Compose stack; “any test without Postgres” |
| **PATH T / prod-like** | Compose (or real) topology: **Postgres + Redis + services**; Worker may use Temporal | SQLite-only unit runs |
| **Live Postgres tests** | Pytest that opens real Postgres (RLS, storage parity, admin parity) via `BRAIN_TEST_DSN` — **prod-like storage**, usually Compose `cu-postgres` | Running full multi-service mesh |
| **Compose E2E** | Opt-in full mesh proof (`CU_COMPOSE_E2E=1` + service URLs + secrets) | Default pre-push |

**One public contract** across PATH L and PATH T (SDK names, payloads, tools). Backends may differ (SQLite vs Postgres, Huey vs Temporal).

---

## 2. What each lane proves

### A. Unit / inproc (always)

- Pure logic, contracts, interceptors, SQLite stores, in-process gRPC.
- Examples: most of `packages/*/tests/`, `services/*/tests/`, many `tests/integration_inproc/*` on SQLite.
- **PATH L factories in tests:** `create_local_brain()`, LocalSupervisor smoke — exercise the **same factories** CLI uses, still inside pytest (not a long-running `local up` process unless a test starts one).

### B. PATH L — CLI local environment

- Operator path: `contextunity local up` → LocalSupervisor lifecycle (Brain/Router/Worker/Forge as configured).
- Storage: SQLite (local brain path under `~/.contextunity` unless sandboxed).
- Worker: Huey / CLI one-shots; **no Temporal**.
- Proof in suite: `tests/integration_inproc/test_local_supervisor_brain_smoke.py` and dual-runtime Huey dispatch tests (`services/worker/tests/test_huey_dispatch.py`).
- Manual smoke (optional): start CLI local, hit SDK against local ports — not required for pre-push.

### C. PATH T storage — prod-like Postgres (Compose)

- Compose service **`postgres`** (`cu-postgres`, pgvector) = production-shaped Brain DB (RLS, `cells`, synapses, …).
- Tests set **`BRAIN_TEST_DSN`** automatically (hooks + root `conftest.py`) — **do not** hand-export for the default gate.
- Proves: RLS isolation, Postgres/SQLite parity, docs ingest, admin parity, live job ledger, etc.
- **Does not** by itself prove Temporal schedules or full mesh RPC between all containers.

### D. PATH T worker durability (Temporal)

- Full Compose worker + Temporal (+ pollers in worker process).
- Product evidence for schedules/embedding consume PATH T — often `CU_COMPOSE_E2E` or documented recipes in phase tasks.
- Ops: [docker-compose](../docker-compose/SKILL.md).

### E. Compose E2E (opt-in)

```bash
# Full mesh evidence only when you intentionally set:
CU_COMPOSE_E2E=1 CU_PROJECT_SECRET=… \
  bash infrastructure/docker/pytest-network.sh tests/integration_inproc/test_live_runtime_roundtrip.py
```

Default pre-push **skips** these two tests by design until E2E env is set.

---

## 3. Default full gate (one command)

From monorepo root `contextunity/`:

```bash
./scripts/hooks/pre-push
# equivalent:
bash scripts/hooks/run-pytest-gate.sh
```

| Step | Behavior |
|------|----------|
| 1 | Ensure Compose **postgres** is up (`docker compose up -d postgres`) |
| 2 | Export `BRAIN_TEST_DSN` / `POSTGRES_DSN` to host `127.0.0.1:POSTGRES_PORT` when reachable |
| 3 | If host cannot reach published ports → `infrastructure/docker/pytest-network.sh` (compose network DNS `cu-postgres`) |
| 4 | Run unit + inproc + live Postgres suites together |
| 5 | Commerce Django contract guards |

**No manual `export BRAIN_TEST_DSN=…` for this gate.**

| Env | Effect |
|-----|--------|
| `CU_REQUIRE_LIVE=1` | default — fail if Postgres cannot be used |
| `CU_REQUIRE_LIVE=0` | unit/inproc only (offline machines) |
| `CU_DISABLE_AUTO_BRAIN_TEST_DSN=1` | disable root `conftest.py` auto-DSN |
| `BRAIN_TEST_DSN=…` | override (must be reachable when set) |

Install hooks once: `./scripts/install-hooks.sh`

### Pre-commit vs pre-push

| Hook | Scope |
|------|--------|
| **pre-commit** | ruff + basedpyright + **staged** pytest (same live-env prep via `lib-test-env.sh`) |
| **pre-push** | **full** gate above |

---

## 4. Targeted runs during coding

Red-Green-Refactor procedure: [tdd](../tdd/SKILL.md).

```bash
uv run --all-packages pytest path/to/test_file.py -q --tb=short
```

If Compose Postgres is already up, root `conftest.py` auto-fills `BRAIN_TEST_DSN` so live-gated tests in that file run without export.

---

## 5. Agent claims (honest green)

| Claim | Required evidence |
|-------|-------------------|
| “Unit green” | Targeted or unit suite only — **not** full DoD |
| “PATH L ok” | Local factories / Huey / CLI smoke as claimed — **not** Postgres RLS |
| “Prod-like storage / RLS ok” | Live Postgres tests ran (gate or explicit DSN), not skipped |
| “PATH T worker / Temporal ok” | Temporal compose evidence, not Huey unit mocks |
| “Full gate green” | `./scripts/hooks/pre-push` exit 0 |
| “Compose E2E green” | `CU_COMPOSE_E2E=1` run with secrets + mesh |

Do **not** say “local + live” as a synonym for “unit + Postgres”. Say:

- **unit/inproc**
- **PATH L (CLI local)**
- **prod-like Postgres (Compose)**
- **PATH T Temporal / mesh** when applicable

---

## 6. Related scripts (source of truth in code)

| Path | Role |
|------|------|
| `scripts/hooks/run-pytest-gate.sh` | Full gate entry |
| `scripts/hooks/lib-test-env.sh` | Ensure postgres + DSN / network mode |
| `scripts/hooks/pre-push` | Thin wrapper → run-pytest-gate |
| `scripts/hooks/pytest-staged.sh` | Pre-commit staged areas + live prep |
| `infrastructure/docker/pytest-network.sh` | Host-blocked → run inside compose network |
| `conftest.py` (repo root) | Auto `BRAIN_TEST_DSN` when host Postgres accepts TCP |

Docker image build / stack logs → [docker-compose](../docker-compose/SKILL.md).
