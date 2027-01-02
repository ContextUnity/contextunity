---
id: B-002
title: Brain Storage Role Enforcement, Handler Authorization Closure, Synapse/Embedding Integrity, SQLite Parity, and Dead-Code Removal
doc_type: contract
status: planned
services:
- brain
- core
release: '0.6'
depends_on:
- B-001
guidance:
  hitl: pro
owners:
- services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_common.py
- services/brain/src/contextunity/brain/service/handlers/memory.py
- services/brain/src/contextunity/brain/service/handlers/blackboard.py
- services/brain/src/contextunity/brain/service/handlers/synapses.py
- services/brain/src/contextunity/brain/storage/sqlite/
- services/brain/src/contextunity/brain/storage/postgres/store/base.py
- services/brain/src/contextunity/brain/storage/postgres/store/blackboard.py
- services/brain/scripts/prune_blackboard.py
- tests/integration/brain/postgres/test_brain_storage_role.py
- services/brain/src/contextunity/brain/service/handlers/udb.py
- services/brain/src/contextunity/brain/service/handlers/outcomes.py
- services/brain/src/contextunity/brain/service/handlers/cell_write.py
- services/brain/src/contextunity/brain/service/handlers/trace_artifact_auth.py
- services/brain/src/contextunity/brain/service/handlers/trace_artifact_support.py
- tests/integration_inproc/brain/test_brain_handler_access.py
- services/brain/src/contextunity/brain/storage/postgres/store/synapses.py
- services/brain/src/contextunity/brain/storage/postgres/store/embedding_jobs_lease.py
- services/brain/src/contextunity/brain/storage/postgres/store/embedding_jobs.py
- services/brain/src/contextunity/brain/storage/sqlite/embedding_jobs.py
- services/brain/tests/test_synapse_integrity.py
- services/brain/tests/_factories/
- services/brain/tests/
- services/brain/src/contextunity/brain/storage/postgres/store/search.py
- services/brain/tests/test_storage_search_parity.py
- services/brain/src/contextunity/brain/
- packages/core/protos/brain.proto
- docs/architecture/brain-service.md
invariants:
- 'INV-BRAIN-RLS-EVERY-WRITE: Every Brain PostgreSQL transaction, including source ingestion, runs under SET LOCAL ROLE brain_app with a concrete tenant id, so RLS applies even when the service DSN is a superuser.'
- 'INV-BRAIN-HANDLER-ACCESS-CHECKS: Every Brain RPC handler validates tenant and user access from the verified token before reading or writing, takes producer and creator identity from the token, bounds payload size, and gates destructive retention behind a dedicated permission with a minimum age.'
- 'INV-BRAIN-LEARNING-INTEGRITY: Synapse Q updates derive from the stored baseline, keep their ledger in an append-only record, and accept a review_id only when the review exists; embedding jobs carry an attempt cap and classify source-managed failures as failures.'
- 'INV-BRAIN-SQLITE-PARITY: The SQLite backend never blocks the event loop, compares timestamps as typed values, partitions vector search by tenant, and returns the same search semantics as PostgreSQL for the shared contract.'
---

# Brain Storage and Handler Hardening

## Outcome and Purpose

Close the non-critical Brain findings from the 2026-12-03 audit (`B1`–`B15`) in
`0.6`, before [P-002](../platform/P-002-service-principal-trace-artifacts.md) (trace
artifact auth), [R-201](../router/R-201-router-dynamic-task-dag-and-durable-continuation.md)
(blackboard stickers), and [B-201](B-201-governed-memory-lifecycle-dualgating-threads-and-linter.md)
(governance) extend the same handlers and stores.

The 2026-12-03 hotfix for audit `C5` edits `service/handlers/memory.py` and the
SQLite/PostgreSQL `conversation_history.py` stores. Re-verify those files before
the first claim; this milestone does not re-admit that fix.

Authority: [ADR-0017](../../adr/0017-auth-runtime-postures-and-signed-project-binding.md),
[ADR-0011](../../adr/0011-graph-first-vector-fallback.md),
[brain service](../../architecture/brain-service.md).

---

## Tasks in this milestone

### task: brain-storage-role-and-schema-bounds

> Note: B-001 deferred one live PostgreSQL regression test to this milestone. In `tests/integration/brain/postgres/test_engram_edge_evidence_live.py` (admit the path first), advance a cited CellEdge and publish an old View between the reads of `get_engram_view` and `get_engram_view_batch`, and assert that the non-current View is not served.

```yaml
task_ref: brain-storage-role-and-schema-bounds
target: "Run ingestion transactions under SET LOCAL ROLE brain_app with a concrete tenant, bound ensure_schema cell loading, and replace the always-failing all-tenant blackboard prune with a per-tenant production janitor"
contract_revision: 1
depends_on:
  - B-001:engram-celledge-subject-receipt-closure
tags: [default]
scope:
  - services/brain/src/contextunity/brain/storage/postgres/store/source_lifecycle_common.py
  - services/brain/src/contextunity/brain/storage/postgres/store/base.py
  - services/brain/src/contextunity/brain/storage/postgres/store/blackboard.py
  - services/brain/scripts/prune_blackboard.py
  - tests/integration/brain/postgres/test_brain_storage_role.py
status: planned
invariants:
  - "INV-BRAIN-RLS-EVERY-WRITE"
acceptance_criteria:
  - "B1 (storage/postgres/store/source_lifecycle_common.py:103-126): GIVEN a superuser DSN WHEN source ingestion writes rows THEN the transaction runs as brain_app with require_concrete_tenant_id, and a cross-tenant row is rejected by RLS."
  - "B2 (base.py:224-230): GIVEN a large store WHEN ensure_schema runs THEN it reads cells in bounded batches instead of loading all cells."
  - "B5 (storage blackboard.py:206-217 + scripts/prune_blackboard.py): GIVEN expired blackboard rows on PostgreSQL WHEN the janitor runs THEN it prunes per tenant under RLS and succeeds; the all-tenant path is removed."
```

### task: brain-handler-authorization-closure

```yaml
task_ref: brain-handler-authorization-closure
target: "Apply validate_tenant_access/validate_user_access in every synapse, UDB, outcome, blackboard, and memory handler, take creator/producer identity from the token, bound blackboard payloads, gate destructive retention, and fix SecurityError construction"
contract_revision: 1
depends_on:
  - B-001:synapse-q-value-aging
tags: [default]
scope:
  - services/brain/src/contextunity/brain/service/handlers/memory.py
  - services/brain/src/contextunity/brain/service/handlers/blackboard.py
  - services/brain/src/contextunity/brain/service/handlers/synapses.py
  - services/brain/src/contextunity/brain/service/handlers/udb.py
  - services/brain/src/contextunity/brain/service/handlers/outcomes.py
  - services/brain/src/contextunity/brain/service/handlers/cell_write.py
  - services/brain/src/contextunity/brain/service/handlers/trace_artifact_auth.py
  - services/brain/src/contextunity/brain/service/handlers/trace_artifact_support.py
  - tests/integration_inproc/brain/test_brain_handler_access.py
status: planned
invariants:
  - "INV-BRAIN-HANDLER-ACCESS-CHECKS"
acceptance_criteria:
  - "B13 (synapses/udb/outcomes/blackboard handlers skip validate_tenant_access/validate_user_access): GIVEN a token for tenant A or user U1 WHEN it reads or writes another tenant's or user's synapse, UDB, outcome, or blackboard rows THEN the handler rejects with PERMISSION_DENIED."
  - "B8 (handlers/blackboard.py): GIVEN a blackboard read outside the token scope, an oversized payload, or a caller-supplied created_by WHEN handled THEN the read is denied, the payload is rejected over the size cap, and created_by comes from the token."
  - "B6 (handlers/memory.py:181-244): GIVEN destructive retention with only trace:write or memory:write, or older_than_days=0 WHEN requested THEN it is rejected; a dedicated retention permission and a minimum age are required."
  - "B14 (trace_artifact_* SecurityError(msg=) wrong kwarg; cell_write.py producer from the token_id suffix): GIVEN an authorization failure in trace-artifact handlers WHEN raised THEN the SecurityError is constructed correctly and mapped to PERMISSION_DENIED; cell_write takes producer identity from the verified token principal."
```

### task: synapse-blackboard-and-embedding-integrity

> Note: B-001 left these items to this task. Admit the extra paths before building.
>
> - B7 ledger: B-001 stores aging receipts in the reserved key `metadata.processed_aging_windows`. Move reward and aging receipts into one append-only table and remove the reserved key from `storage/synapse_row_contract.py` and `synapse_aging.py`. Until then a keyed reward is refused on a Synapse whose `metadata.processed_reward_events` is not a list of strings, and `record_synapse` still accepts such a value; decide how the migration treats those rows.
> - Candidate selection: `query_synapses` ranks by `q_composite` and has no staleness filter, so fresh or excluded high-Q rows can hide stale rows beyond `aging_max_candidates_per_cycle`. Add a stale-before filter ordered by `updated_at` before `synapses.aging_enabled` is set in production.
> - JSON limits: canonical writes accept Synapse JSON that canonical reads reject, which fails `query_synapses` for the whole tenant. SQLite reads fail above 200 nesting levels; PostgreSQL reads raise raw `RecursionError` at several hundred levels and `ValueError` above 4300 integer digits. Bound depth and digits at ingress and map decode failures to typed storage errors.
> - Live PostgreSQL proof: add `tests/integration/brain/postgres/test_synapse_aging_live.py` for `apply_synapse_q_updates` and `run_synapse_aging_cycle` (JSONB numeric precision, ledger replay, row-lock recheck, tenant scope with RLS off, tie-break order, constant statement count).
> - Evidence lock order (PostgreSQL): writers still deadlock with aging off. Reproduced live: an outcome write (trace, then Synapses in verdict order) against Engram curation that cites the Synapse before its trace, and against CellEdge create or revise that cites the same Synapses in the opposite order. Found by reading: outcome against Engram reads (`get_engram`, `query_engrams`), which lock evidence `FOR SHARE`; the three-way case outcome, CellEdge revise, curation; and trace retention deletes, which lock in scan order. Design P-LOCK-V1: each transaction locks its whole batch once, before any write, each table sorted by primary key, in the order `execution_traces`, `synapses`, `debug_cases`, `debug_case_occurrences`, `execution_trace_artifacts`, `cell_sources`, `cells`, `cell_edges` with `cell_edge_revisions`, `engrams` with `engram_revisions`. A trace known only through a Synapse or debug case is found by an unlocked read and rechecked under the locks. Engram reads use a repeatable-read snapshot without row locks. Aging stays outside this order because it skips rows a peer holds.
> - Evidence lookup: `resolve_engrams_by_evidence_refs` reads only the dependency tables, so it may return ids and hashes of an Engram whose Synapse or trace evidence is outdated, which `GetEngram` and both View reads refuse. Reproduced on SQLite and PostgreSQL.

```yaml
task_ref: synapse-blackboard-and-embedding-integrity
target: "Derive Q updates from the stored baseline with an append-only ledger, validate RecordSynapse before blackboard side effects, cap embedding job attempts, close the pending-limit race, and classify source-managed embedding failures"
contract_revision: 1
depends_on:
  - brain-handler-authorization-closure
  - brain-storage-role-and-schema-bounds
tags: [default]
scope:
  - services/brain/src/contextunity/brain/service/handlers/synapses.py
  - services/brain/src/contextunity/brain/storage/postgres/store/synapses.py
  - services/brain/src/contextunity/brain/storage/sqlite/synapses.py
  - services/brain/src/contextunity/brain/storage/postgres/store/embedding_jobs_lease.py
  - services/brain/src/contextunity/brain/storage/postgres/store/embedding_jobs.py
  - services/brain/src/contextunity/brain/storage/sqlite/embedding_jobs.py
  - services/brain/src/contextunity/brain/storage/embedding_jobs.py
  - services/brain/tests/test_synapse_integrity.py
status: planned
invariants:
  - "INV-BRAIN-LEARNING-INTEGRITY"
acceptance_criteria:
  - "B7 (handlers/synapses.py:87-135): GIVEN a Q update carrying a caller baseline or an unknown review_id WHEN applied THEN the update derives from the stored baseline, the ledger entry is append-only outside mutable metadata, and an unknown review_id is rejected."
  - "B12 (AUD-002 U2-028, U2-046 — RecordSynapse writes blackboard before validation; embedding jobs without an attempt cap; pending-limit race and duplicate idempotency_key conflict in both Postgres and SQLite): GIVEN an invalid RecordSynapse WHEN handled THEN no blackboard row is written; GIVEN concurrent enqueues at the pending limit or identical idempotency_key WHEN raced across connections THEN the limit holds and duplicate replay returns the winner with accepted=False instead of a unique constraint error."
  - "B3 (embedding_jobs_lease.py:205-223): GIVEN a source-managed cell whose embedding fails WHEN recorded THEN the job is marked failed with the real reason, not content_superseded, and is not retried forever."
```

### task: sqlite-runtime-and-search-parity

> Note: the SQLite side of B4, B10, and B11 was addressed by hotfix run `brain-sqlite-local-repair` (delivery commit `508caca4`); re-verify the remaining scope (PostgreSQL parity and B9) before building this task.

```yaml
task_ref: sqlite-runtime-and-search-parity
target: "Move SQLite I/O off the event loop, disable extension loading after setup, compare timestamps as typed values, partition SQLite vector search by tenant, align SQLite/PostgreSQL search semantics, and make the PostgreSQL lexical predicate index-backed"
contract_revision: 1
depends_on:
  - brain-storage-role-and-schema-bounds
  - synapse-blackboard-and-embedding-integrity
tags: [default]
scope:
  - services/brain/src/contextunity/brain/storage/sqlite/
  - services/brain/src/contextunity/brain/storage/postgres/store/search.py
  - services/brain/tests/test_storage_search_parity.py
status: planned
invariants:
  - "INV-BRAIN-SQLITE-PARITY"
acceptance_criteria:
  - "B10 (sqlite blocking event loop, 118 async defs without to_thread; enable_load_extension left on): GIVEN concurrent SQLite requests WHEN served THEN database calls run off the event loop and extension loading is disabled after sqlite-vec loads."
  - "B4 (sqlite conversation_history.py:97,147,216; traces.py:150,216): GIVEN timestamps in mixed text formats WHEN filtered by time THEN comparisons use normalized typed values and return the same rows as PostgreSQL."
  - "B11 (sqlite vs postgres search semantics diverge; sqlite vector search not tenant-partitioned): GIVEN the shared search contract suite WHEN run on both backends THEN results match, and SQLite vector search never returns another tenant's rows."
  - "B9 (storage/postgres/store/search.py:100-107): GIVEN lexical search on PostgreSQL WHEN planned THEN EXPLAIN shows the GIN index in use."
```

### task: brain-dead-code-and-duplicate-cleanup

> Note: also remove `is_already_processed` and `mark_processed` from `reward_policy.py`; they have no production caller since B-001. Admit `services/brain/tests/test_reward_policy.py`, which tests them.

```yaml
task_ref: brain-dead-code-and-duplicate-cleanup
target: "Remove the retired MatchDuckDB RPC and payloads, unused admin upserts, the decay_synapses stub, duplicated token validators and index DDL, and stale doc references"
contract_revision: 1
depends_on:
  - brain-handler-authorization-closure
  - sqlite-runtime-and-search-parity
  - brain-analytics-privacy-pool-and-pagination-parity
tags: [default]
scope:
  - services/brain/src/contextunity/brain/
  - packages/core/protos/brain.proto
  - docs/architecture/brain-service.md
status: planned
invariants:
  - "INV-BRAIN-HANDLER-ACCESS-CHECKS"
acceptance_criteria:
  - "B15 (MatchDuckDBPayload + brain.proto MatchDuckDB RPC, admin.py upsert_cell..., decay_synapses stub, duplicated validate_token_for_read/write, duplicate index DDL; brain-service.md lists storage/duckdb_store.py): GIVEN code_map_impact proving zero platform callers WHEN cleanup runs THEN those symbols, the RPC, and the duplicate DDL are removed, one token validator remains, and brain-service.md lists only live modules."
```

### task: brain-analytics-privacy-pool-and-pagination-parity

```yaml
task_ref: brain-analytics-privacy-pool-and-pagination-parity
target: "Fix Brain AdminGetCells private cell preview leak (AUD-002 active U2-011), guard PostgresStoreBase._get_pool() with an asyncio.Lock and close the owned Postgres pool on serve() teardown/schema failure (AUD-002 active U2-051), and address the Brain side of cross-package analytics/storage defects: canonical cost_micros and security_flags.codes with UTC hour buckets and bounded SQLite queries (U2-068, U2-074, U2-093), and UUID::text PK index bypasses and id DESC pagination tie-breakers (U2-072, U2-078)"
contract_revision: 1
max_net_loc: 420
depends_on:
  - sqlite-runtime-and-search-parity
tags: [default]
scope:
  - services/brain/src/contextunity/brain/service/handlers/admin.py
  - services/brain/src/contextunity/brain/service/server.py
  - services/brain/src/contextunity/brain/service/brain_service.py
  - services/brain/src/contextunity/brain/service/composition.py
  - services/brain/src/contextunity/brain/storage/postgres/store/admin.py
  - services/brain/src/contextunity/brain/storage/postgres/store/base.py
  - services/brain/src/contextunity/brain/storage/sqlite/admin_analytics_ops.py
  - services/brain/src/contextunity/brain/storage/sqlite/admin_trace_ops.py
  - services/brain/src/contextunity/brain/storage/sqlite/admin_memory_ops.py
  - services/brain/tests/test_admin_analytics_parity.py
status: planned
invariants:
  - "INV-BRAIN-HANDLER-ACCESS-CHECKS"
  - "INV-BRAIN-SQLITE-PARITY"
acceptance_criteria:
  - "GIVEN v1 terminal traces with cost_micros and security_flags.codes, visibility='private' BrainCells, tied created_at pages, concurrent _get_pool() calls, and serve() shutdown/schema failure WHEN exercised across SQLite and PostgreSQL THEN AdminGetCells redacts/excludes private cells for non-owners, analytics report non-zero cost and security counts with UTC hour parity (0 hits on AUDIT-BRAIN-ANALYTICS-NO-LEGACY-TOTAL-COST, AUDIT-BRAIN-ANALYTICS-NO-LEGACY-SECURITY-EVENTS, AUDIT-BRAIN-SQLITE-HOUR-BUCKET-NO-MINUTES), pagination is deterministic via (created_at DESC, id DESC), PostgresStoreBase._get_pool() serializes lazy pool creation under an asyncio.Lock, and serve() always closes its owned storage pool on shutdown or startup schema failure (U2-051)."
```

### task: brain-unit-factories-and-matrices

```yaml
task_ref: brain-unit-factories-and-matrices
target: "Extract repeated Brain storage/handler fakes and payload builders into typed services/brain/tests/_factories/ and consolidate redundant unit suites onto @pytest.mark.parametrize matrices (folded P-307 Brain slice)"
contract_revision: 1
max_net_loc: 300
depends_on:
  - brain-analytics-privacy-pool-and-pagination-parity
  - brain-dead-code-and-duplicate-cleanup
tags: [default]
scope:
  - services/brain/tests/_factories/
  - services/brain/tests/
status: planned
invariants:
  - "INV-BRAIN-SQLITE-PARITY"
acceptance_criteria:
  - "GIVEN repeated Brain storage/handler fakes across >=2 unit modules WHEN consolidated into typed _factories/ helpers (zero Any/cast) and @pytest.mark.parametrize matrices THEN all Brain lightweight pytest suites pass with zero lost edge cases."
```

Removing `MatchDuckDB` from `brain.proto` breaks the Commerce extension client
`brain_duckdb.py` (audit `E11`); the release notes name the removal and the
Commerce repository deletes its client in the same lockstep release.
