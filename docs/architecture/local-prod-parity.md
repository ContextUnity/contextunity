# Local / Production Placement Parity

**Status:** active
**Updated:** 2026-07-11
**Audience:** platform implementers, agents, operators

This document states how ContextUnity keeps **one public contract** across local and production placement, and where **backends may differ**. It is the code-facing counterpart to planner dual-runtime and local-mode doctrine.

**Related**

| Doc | Role |
|-----|------|
| [architecture.md](../../architecture.md) | Service map |
| [worker-temporal.md](worker-temporal.md) | Worker PATH L vs PATH T operations |
| [cli-architecture.md](cli-architecture.md) | `contextunity local up` |
| [security-model.md](security-model.md) | Token / Shield posture |
| [testing-standards.md](testing-standards.md) | How to prove parity |
| Planner DoD §8 + each `phase-XX.md` dual-runtime section | Phase gates |
| [H-platform-worker-dual-runtime-parity.md](../../../planner/plans/active/H-platform-worker-dual-runtime-parity.md) | Engine parity tracking (not product E2E) |

---

## 1. Principle

```text
SAME:  manifests, graph definitions, SDK method names, payload models,
       tool bindings, error codes, feature-flag names, Event/DLQ shapes

MAY DIFFER: process topology, storage engine, task engine, secret backend,
            object store, embedder host, discovery, crypto strength
```

**Invariant:** business workflows and agent graphs do not change when moving from `contextunity local up` to multi-host compose/production. Only infrastructure adapters change.

**Forbidden**

| Anti-pattern | Why |
|--------------|-----|
| Second public API for local (`LocalBrainClient` with different methods) | Agents and tests diverge |
| Silent no-op success on local (Huey “completed” without side effects) | Local green, prod broken / reverse |
| Prod-only DoD (“Temporal workflow registered” = done) | Local DX and CP local-parity fail |
| Different payload field names per backend | SDK/tool breakage |
| Unlabeled weak crypto presented as production-equivalent | Security footgun |

---

## 2. Placement matrix (local vs production)

| Plane | Shared contract | Local placement | Production placement | Proof style |
|-------|-----------------|-----------------|----------------------|-------------|
| **Service API** | gRPC + ContextUnit + ContextToken | In-process / loopback ports (`create_local_*`) | Multi-host service mesh | Same SDK tests against both |
| **Brain storage** | cells, blackboard, synapses, episodes, embedding job APIs | SQLite + sqlite-vec (where enabled) | Postgres + RLS + pgvector | Storage parity suites |
| **Worker execution** | Shared `run_<job>` + request/result models | PATH L: Huey and/or CLI one-shot; **no Temporal process** | PATH T: Temporal schedules + activities | Dual-runtime tests (see §3) |
| **Router** | Graphs, tools, conductor, memory injection | Same Router process; points at local Brain/Worker | Same contracts; remote endpoints | Inproc + integration |
| **Shield** | Secret/sign/encrypt RPC shapes | HMAC / env / sqlite vault; labeled **weaker** | Ed25519, Vault/KMS, prodlike fail-closed | Explicit posture tests |
| **Object / cold / CAS** | Object URI + `content_hash` | Filesystem or MinIO | S3 / R2-compatible | Same import/export APIs |
| **Vectors / embeddings** | Cell embedding columns + job status enum | Configured Brain embedder; optional sqlite-vec | Configured Brain embedder (default image bundles pinned ONNX); PG `vector` | Status + `vector_present`, not metadata alone |
| **Discovery** | Service identity + tenant scope | In-process / optional Redis | Redis (or equiv) registry | Bootstrap same env keys |
| **Observability** | Event envelope; DLQ-0 schema | LocalFileDlqWriter JSONL; fixtures | Event Journal (Phase 4+) | Same event_type / redaction rules |
| **Fixtures** | Phase fixture loader shapes | `golden` profile (small, committed) | `parity` / `scale` generated | Same keys; different volume |
| **GPU / heavy jobs** | Strongman/distill workflow payload | Dry-run / skip with **explicit reason** | Temporal + GPU isolation | Never silent success |

---

## 3. Worker dual-runtime (PATH L / PATH T)

Worker is the most common place dual placement is **mis-implemented**. Target shape:

```text
┌──────────────────────────────────────────────┐
│ SHARED CORE                                  │
│  run_<job>(request, *, brain, dlq, …)        │
│  no temporalio, no huey imports              │
└───────────────────┬──────────────────────────┘
                    │
     ┌──────────────┴──────────────┐
     ▼                             ▼
 PATH L                          PATH T
 CLI one-shot                    @workflow / @activity
 Huey start_workflow → run_*     Temporal schedule / StartWorkflow
 No Temporal server              Temporal server required
```

| Obligation | PATH L | PATH T |
|------------|--------|--------|
| Run shared core | Required | Required |
| Periodic schedule | Huey tick **or** fail-closed `schedules_require_temporal` + CLI | Temporal Schedule |
| `StartWorkflow` | Must call `run_*` (no simulate-success) | Starts Temporal workflow |
| Retry / backoff | Huey/simple loops | Workflow-deterministic timers / retry policy |
| HA / multi-host | Single process | Temporal cluster |
| Proof | Tests **without** Temporal process | Compose/live Temporal when schedules claimed |

**Engine parity (PATH L):** Huey dispatches registered types to shared `run_*` (no simulate-success); schedules fail-closed. **PATH T compose:** `docker-compose.yml` runs Temporal (+ UI) on the shared Postgres (`temporal` / `temporal_visibility` DBs) and a **single** `worker` service (gRPC + in-process Temporal pollers).

---

## 4. Service-by-service notes

### 4.1 Brain

| Concern | Shared | Local | Prod |
|---------|--------|-------|------|
| Public API | UpsertCell, QueryCells, blackboard, synapses, embedding RPCs | Same method names | Same |
| Storage | Storage protocol / mixins | `SqliteBrainStore` | `PostgresBrainStore` + RLS |
| Tenant isolation | Token + app checks | App-layer isolation if no RLS | Postgres RLS + token |
| Embeddings | Job ledger + status | May skip vec backend → truthful `skipped` | Persist `cells.embedding` |

### 4.2 Router

| Concern | Shared | Local | Prod |
|---------|--------|-------|------|
| Graphs / tools / conductor | Manifest + compiler contracts | Same | Same |
| Brain/Worker clients | SDK | Localhost endpoints | Discovered / configured hosts |
| Auto-extract | Same policy modules | Background asyncio | Same; enqueue to Brain |

Router must not embed a second “local graph schema”.

### 4.3 Worker

See §3 and [worker-temporal.md](worker-temporal.md).

| Mode | Command | Runs Temporal poller? |
|------|---------|------------------------|
| gRPC / local | `python -m contextunity.worker` | No |
| Temporal | `… --temporal` | Yes |

CLI one-shots (e.g. `contextworker memory-synthesis`) call **shared runtime** directly — preferred PATH L admin path.

### 4.4 Shield

| Concern | Shared | Local | Prod |
|---------|--------|-------|------|
| RPC surface | Encrypt/Decrypt, secrets, sign (as implemented) | Same names | Same |
| Authority | Documented | HMAC / session / bootstrap allowed; **label weaker** | Ed25519 / production backends; no silent fallback to unsigned |
| Secrets store | Backend factory | `env` / `sqlite` | `postgres` / `vault` when implemented |

### 4.5 Forge

| Concern | Shared | Local | Prod |
|---------|--------|-------|------|
| Admin/MCP tools | Same tool names and payload shapes | Points at local Brain | Points at cluster Brain |
| Worker kicks | Same StartWorkflow / CLI semantics | Must work without Temporal if PATH L | Temporal when deployed |

Forge must show **backend engine honestly** (`huey` vs `temporal`), not imply Temporal-only.

### 4.6 CLI / LocalSupervisor

`contextunity local up` (see [cli-architecture.md](cli-architecture.md)):

- Local Brain (SQLite), local Worker (Huey-oriented), Router, lightweight Shield
- **Does not** require Temporal for core DX
- Missing GPU/Borg/object features: **explicit skip/label**, not fake success

---

## 5. Config surface (same keys, different values)

| Layer | Local typical | Production typical |
|-------|---------------|--------------------|
| `WORKER_ENGINE` | `huey` | `temporal` (gRPC + in-process pollers in one Worker) |
| `TEMPORAL_HOST` | unset / unused on PATH L | `temporal:7233` or cluster |
| Brain DSN / mode | SQLite path | Postgres DSN + schema |
| `SHIELD_SECRET_BACKEND` | `env` / `sqlite` | vault/postgres |
| Embedder | local / mock in tests | production model endpoint |
| Object store | file:// or MinIO | s3:// / R2 |
| Feature flags | often off by default | staged enable |

**Rule:** request payloads must **not** override engine, DLQ path, Brain endpoint, or catalog roots (fail closed / config-owned).

---

## 6. How to prove parity

| Level | What | Example |
|-------|------|---------|
| Unit | Shared `run_*` with fakes | No Temporal/Huey imports in runtime module |
| Contract | Same SDK method against sqlite + postgres | Brain storage parity tests |
| PATH L | No Temporal process | CLI or Huey → real side effects |
| PATH T | Temporal present | Schedule or StartWorkflow → same side effects |
| Security | Same deny codes | Token/tenant fail closed both placements |
| Posture | Local weaker crypto **labeled** | Prod fail-closed if vault missing |

**Do not** count as parity:

- Mock-only admin answers
- Huey status `completed` without Brain writes
- “Workflow registered” without a consume path

---

## 7. Phase map (where parity is gated)

| Phase | Local/prod dual themes |
|-------|------------------------|
| **1** | Storage backend abstraction; local mode scaffold; Huey without Temporal for `local up` |
| **2** | Synapse API local + Postgres parity |
| **3** | Worker dual-runtime (synthesis, embedding); Brain cells sqlite/PG; fixture golden/scale |
| **4** | Event envelope; DLQ local adapter vs Journal; synthesis events on PATH L and T |
| **5** | Cold export fs/MinIO vs S3; Consolidation Cycle Worker PATH L offline |
| **6** | HMAC/bootstrap vs production signing; Worker only if used for swap activities |
| **7** | Full actor dual-runtime; gate 14 Huey vs Temporal |
| **8** | Forge → Worker without Temporal-only UX |
| **9** | Auditor dual-runtime |
| **10** | CAS/Borg/LoRA capability matrix; `local up` command parity with skips |

Normative phase text lives under each phase’s **Worker dual-runtime contract** and CP local-parity gates. This file is the **stable code-repo summary**.

---

## 8. Checklist for new features

Before claiming local/prod support:

- [ ] One public contract (proto/SDK/CLI flags) documented
- [ ] Shared core path (handler or `run_*`) has no engine-specific business forks
- [ ] Local backend chosen and **labeled** if weaker
- [ ] Production backend chosen; fail-closed if missing in prodlike
- [ ] PATH L proof (if Worker) without Temporal
- [ ] PATH T proof (if schedules/HA claimed) with Temporal
- [ ] Same error codes and event types both sides
- [ ] No simulate-success stubs left on registered workflows

---

## 9. One-line summary

**One contract, many placements: local and production may swap storage, Worker engine, crypto, and object stores — never the public API, payload shape, or silent success semantics.**
