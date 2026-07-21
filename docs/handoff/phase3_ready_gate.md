# Phase 3 readiness gate (from Phase 2 / CP-2)

> Historical Phase 2 → Phase 3 handoff. “Still build” items reflect the handoff
> date, not current planner status.

**Status:** CLOSED — Phase 2 CP-2 passed 2026-07-08  
**Planner source:** `planner/roadmap/phase-02/tasks/phase-3-readiness-handoff.md`, `phase-02.md` §14  
**Code root:** `contextunity/`

## What Phase 3 may safely assume

| # | Assumption | Evidence |
|---|------------|----------|
| 1 | BrainSynapse is queryable through canonical SDK and Router tool names | SDK: `packages/core/src/contextunity/core/sdk/clients/brain/synapses.py` (`record_synapse`, `query_synapses`, `update_synapse_q`). Proto: `RecordSynapse` / `QuerySynapses` / `UpdateSynapseQ`. Router tools: `brain_synapse_query`, `brain_synapse_record`, `brain_synapse_update_q`. |
| 2 | Q-values are deterministic and safe from infra/upstream poisoning | `packages/core/src/contextunity/core/faults.py` — only `agent_fault` in `Q_PENALIZING_FAULT_CLASSES`. `UpdateSynapseQPayload` requires `review_id` for non-agent fault Q changes. `reward_policy.py` applies reward sources with node-role scope. |
| 3 | Tenant isolation re-proven for Synapse records | Live: `tests/integration_inproc/test_brain_synapses_rls_tenant_isolation_live.py` (Postgres RLS + real service). Unit/storage isolation in storage parity. |
| 4 | Memory injection can include bounded Synapse summaries without N+1 Brain calls | `memory_injection.py` injects `_memory_synapse_query` for deep/research; per-run cache in `brain_synapse_query` executor (`state["dynamic"]["_synapse_query_cache"]`). Residual public-config naming is Phase 3 M04. |
| 5 | `_doc` documentation references are BrainCells with metadata/visibility | `brain/docs_ingest.py`, `test_docs_as_memory.py`. Phase 3 M03 expanded proto/config/`[DOC:type]` extractors. |
| 6 | `_test` fixtures excluded from production learning/export by default | `reward_policy._TRAINING_EXCLUDED_TENANTS = frozenset({"_test", "_doc"})` |
| 7 | Typed negative-path envelopes and DLQ-0 fallback suitable for later idempotent UDB occurrence ingestion; no generic Event Journal product is implied | `core/faults.py` fault-event composition + DLQ-0 tests in `packages/core/tests/test_faults.py` |
| 8 | Local and production backends share the same public contract | SQLite + Postgres implement `BrainStorageProtocol` synapse methods; `test_storage_parity.py` |

## Feature flags Phase 3 inherits

| Flag | Default | Notes |
|------|---------|-------|
| `brain.yml: synapses.enabled` | `false` | Handlers raise when off |
| `router.yml: memory.synapse_lookup.enabled` | `false` | Compiler injection gate |
| Env | `CU_BRAIN_SYNAPSES_ENABLED`, `CU_ROUTER_MEMORY_SYNAPSE_LOOKUP_ENABLED` | See config env contracts |

## What Phase 3 must still build (not in CP-2)

| Item | Phase 3 owner |
|------|----------------|
| Auto-extract conversations → BrainCells | M02 (done 2026-07-08) |
| Full docs ingestion under `_doc` | M03 (done 2026-07-08) |
| Memory injection public config + residual rename (`experience_*` → synapse) | **M04** |
| CheapestViable + RouterConductor + Synapse Q model selection | M05 |
| Memory Synthesis Workflow foundation | M06 |
| Formal tenant/docs/test policy pack | M07 |
| CLI docs/model-pool surface | M08 |
| CP-3 benchmarks + Phase 4 handoff | M10 |
| `decay_synapses` activation (if still feature-flagged off) | Confirm in storage adapter / M06 or later |

## Performance baselines Phase 3 reuses

From `services/brain/tests/unit/test_synapse_performance_benchmarks.py` (local Postgres, isolation run):

| Op | Target | Measured | Status |
|----|--------|----------|--------|
| Record Synapse | p95 ≤ 5 ms | ~13 ms | Accepted mitigation: WAL fsync floor |
| Update Q | p95 ≤ 5 ms | ~8.5 ms | Same fsync mitigation |
| Query 10k | p95 ≤ 15 ms | ~13.7 ms | **Met** after `synapses_tenant_q_composite_idx` |
| DLQ-0 write | p95 ≤ 2 ms | ~0.24 ms | Met |

## Closure rule

Phase 3 kickoff and M05+ work must cite this document (or `planner/roadmap/phase-02/milestone.md` CP-2 section) for "current Synapse state" claims — do not re-litigate CP-2 scope inside Phase 3 tasks.
