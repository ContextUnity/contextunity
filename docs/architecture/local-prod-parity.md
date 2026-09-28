# Local / Production Placement Parity

**Status:** active
**Updated:** 2026-07-14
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
| [ADR-0015](../adr/0015-encrypted-external-object-offload.md) | Trusted-local vs encrypted-external object boundary and authority split |
| Planner DoD §8 + each `phase-XX.md` dual-runtime section | Phase gates |
| [H-platform-worker-dual-runtime-parity.md](../../../planner/plans/active/H-platform-worker-dual-runtime-parity.md) | Engine parity tracking (not product E2E) |

---

## 1. Principle

```text
SAME:  manifests, graph definitions, SDK method names, payload models,
       typed object-ref union, signed protection receipt, tool bindings,
       error codes, feature-flag names, Execution Trace/UDB/DLQ shapes

MAY DIFFER: process topology, storage engine, task engine, secret backend,
            object-store adapter, embedder host, discovery, key backend/profile
```

**Invariant:** business workflows and agent graphs do not change when moving from `contextunity local up` to multi-host compose/production. Only infrastructure adapters change.

**External-object invariant:** trusted-local references and encrypted-external
references are different contract variants. Any backend configured as external
(local MinIO included when used to exercise that posture) receives ciphertext
only; local mode may not obtain parity by silently writing plaintext externally.

**Forbidden**

| Anti-pattern | Why |
|--------------|-----|
| Second public API for local (`LocalBrainClient` with different methods) | Agents and tests diverge |
| Silent no-op success on local (Huey “completed” without side effects) | Local green, prod broken / reverse |
| Prod-only DoD (“Temporal workflow registered” = done) | Local DX and CP local-parity fail |
| Different payload field names per backend | SDK/tool breakage |
| Unlabeled weak crypto presented as production-equivalent | Security footgun |
| `file://`, MinIO and S3/R2 treated as interchangeable raw URIs | Erases the trust boundary and permits plaintext external writes |

---

## 2. Placement matrix (local vs production)

| Plane | Shared contract | Local placement | Production placement | Proof style |
|-------|-----------------|-----------------|----------------------|-------------|
| **Service API** | gRPC + ContextUnit + ContextToken | In-process / loopback ports (`create_local_*`) | Multi-host service mesh | Same SDK tests against both |
| **Brain storage** | cells, blackboard, synapses, episodes, embedding job APIs | SQLite + sqlite-vec (where enabled) | Postgres + RLS + pgvector | Storage parity suites |
| **Worker execution** | Shared `run_<job>` + request/result models | PATH L: Huey and/or CLI one-shot; **no Temporal process** | PATH T: Temporal schedules + activities | Dual-runtime tests (see §3) |
| **Router** | Graphs, tools, conductor, memory injection | Same Router process; points at local Brain/Worker | Same contracts; remote endpoints | Inproc + integration |
| **Shield** | External-object protection request, key epoch/policy decision, signed ref/receipt; secret/sign surfaces | HMAC / env / sqlite vault or local key backend, labeled **weaker** | Ed25519, Vault/KMS, prodlike fail-closed | Explicit posture plus deny/no-plaintext tests |
| **Object / cold / Content-Addressable Storage** | Closed `TrustedLocalObjectRef` / `ExternalOffloadCandidate` / `EncryptedExternalObjectRef` union; optional opaque Phase 10 CAS binding over the durable ref | Trusted-local filesystem for Phase 5; MinIO only through the Phase 6 encrypted-external path | S3 / R2-compatible ciphertext objects | Same protection/import/export APIs and signed metadata ref/receipt; direct refs remain valid without CAS storage |
| **Vectors / embeddings** | Cell embedding columns + job status enum | Configured Brain embedder; optional sqlite-vec | Configured Brain embedder (default image bundles pinned ONNX); PG `vector` | Status + `vector_present`, not metadata alone |
| **Discovery** | Service identity + tenant scope | In-process / optional Redis | Redis (or equiv) registry | Bootstrap same env keys |
| **Execution/debug evidence** | Brain Execution Trace; UDB `FaultOccurrence`; DLQ-0 fallback | Same trace contract; LocalFileDlqWriter JSONL for bounded unavailable UDB input | Direct UDB delivery plus bounded per-instance JSONL emergency spool; no HA/persistent-spool claim | Same IDs, bounds, redaction, replay semantics; optional Redis health state is non-authoritative |
| **Technical telemetry** | OTel instrumentation/export contract when enabled | Disabled or local Collector/backend | Deployment-approved OTLP backend/Collector | Export failure never invalidates Execution Trace or UDB |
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
| RPC surface | External-object protect/read evidence plus secrets/sign (Phase 6 target; current loose Encrypt/Decrypt stubs are not proof) | Same typed contract | Same typed contract |
| Authority | Shield owns keys, crypto policy/approval and signed protection receipts; the domain owns its logical pointer; Worker owns bounded I/O only | HMAC / session / bootstrap and local key backend allowed; **label weaker** | Ed25519 / Vault/KMS production backends; no silent fallback to unsigned or plaintext |
| Secrets store | Backend factory | `env` / `sqlite` | `postgres` / `vault` when implemented |

### 4.5 Forge

| Concern | Shared | Local | Prod |
|---------|--------|-------|------|
| Dashboard and operator CLI | Same operator behavior and authenticated Brain RPCs | Points at local Brain | Points at cluster Brain |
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
| Trusted-local object source | `file://` under configured project/local root | deployment-specific trusted staging volume |
| Encrypted external object store | MinIO through ADR-0015 protection path | S3/R2-compatible through ADR-0015 protection path |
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
| External-object seam | Candidate → encrypted bytes → signed ref/receipt → domain pointer compare-and-swap | No plaintext fallback, no key material in Worker/store/ref |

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
| **5** | Trusted-local cold export (`file://`) plus typed external-offload candidate; Consolidation Cycle Worker PATH L offline |
| **6** | Encrypted external MinIO vs S3/R2, signed metadata ref/receipt, HMAC/local-key posture vs production signing/KMS; Worker runs bounded I/O/swap activities but never owns keys or the domain pointer |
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
- [ ] Trusted-local and encrypted-external ref variants cannot be confused
- [ ] External backend receives ciphertext only; signed ref/receipt contains no plaintext or key material
- [ ] Shield key/approval, Worker I/O, and domain-owner pointer compare-and-swap authorities are proven separately
- [ ] PATH L proof (if Worker) without Temporal
- [ ] PATH T proof (if schedules/HA claimed) with Temporal
- [ ] Same error codes and event types both sides
- [ ] No simulate-success stubs left on registered workflows

---

## 9. One-line summary

**One contract, many placements: local and production may swap storage, Worker
engine, key backend/profile, and object-store adapter—never the public API,
typed trust boundary, ciphertext-only external-write rule, signed protection
evidence, or silent-success semantics.**
