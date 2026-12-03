---
title: "Memory Synthesis observability runbook"
doc_type: guide
---

# Memory Synthesis observability runbook

Memory Synthesis is Worker-owned maintenance over admitted Conversation History.
It creates canonical BrainCells and updates owning BrainSynapse/retention results;
its Execution Trace is journey evidence only. It never creates BrainEngrams and
never promotes Trace or UDB content into memory.

## Enable the bounded observer

Memory Synthesis and embedding enrichment remain default-off. Configure an exact
Worker tenant allowlist and enable the observer independently:

```dotenv
WORKER_TENANTS=acme
WORKER_MEMORY_SYNTHESIS_ENABLED=true
WORKER_EMBEDDING_ENRICHMENT_ENABLED=true
WORKER_MEMORY_SYNTHESIS_OBSERVABILITY_ENABLED=true
WORKER_MEMORY_SYNTHESIS_UDB_ENABLED=true
CU_BRAIN_UDB_ENABLED=true
WORKER_MEMORY_SYNTHESIS_OBSERVER_MAX_ATTEMPTS=2
WORKER_MEMORY_SYNTHESIS_MAX_TRACE_STEPS=16
```

`WORKER_MEMORY_SYNTHESIS_UDB_ENABLED=true` is invalid unless observability is
enabled. Trace/UDB delivery attempts are idempotent and bounded to 1–3. The
lifecycle-step ceiling is bounded to 9–16. PATH L and PATH T resolve the same
Worker configuration; workflow requests cannot override observer, endpoint,
retry, DLQ, or tenant policy.

The Worker token must be tenant-scoped and include Brain write, Trace write and
UDB permissions provisioned by the platform authority. Never place bearer tokens,
credentials, content, provider payloads, or exception text in a workflow request.

## PATH L — Huey/local runtime

Run a dry batch first:

```bash
uv run contextworker memory-synthesis --tenant acme --dry-run
```

Then run the admitted batch:

```bash
uv run contextworker memory-synthesis --tenant acme
```

The JSON result contains domain counters plus bounded `evidence.run`,
`evidence.steps`, `evidence.trace_outcome`, and an optional
`evidence.fault_occurrence_id`. It never contains source conversation or
candidate content.

## PATH T — Temporal runtime

Start the registered Worker with the same C0 environment:

```bash
uv run contextworker temporal --modules memory-synthesis
```

Start `MemorySynthesisWorkflow` on task queue `memory-synthesis` with a JSON
request containing only the typed `MemorySynthesisRequest` fields. Temporal's
workflow remains deterministic; all Brain, Trace and UDB effects execute inside
the Temporal activity named `contextunity.worker.memory_synthesis.run`
([`run_memory_synthesis_activity`](../../services/worker/src/contextunity/worker/jobs/memory_synthesis.py)
in module `contextunity.worker.jobs.memory_synthesis`) with an explicit ten-minute activity
timeout and one engine-level attempt. The shared observer owns its own bounded,
idempotent delivery attempts.

## Inspect authoritative evidence

List the Brain-owned terminal trace:

```bash
uv run contextunity-forge traces --tenant acme --hours 24 --json
```

Successful and threshold-skipped runs produce no UDB occurrence. For a failed or
degraded result, use its `fault_occurrence_id` to locate the correlated DebugCase,
then inspect the authorized case ID:

```bash
uv run contextunity-forge debug-case <case-id> --tenant acme --json
```

A terminal trace contains only closed lifecycle names, UUID refs, status,
duration, zero model usage, and fault refs. Candidate counts and mutation results
remain in the typed Memory Synthesis result and owning Brain records. Raw
Conversation History, candidate text, PII, secrets, exception messages and DLQ
payload bytes are forbidden from Trace and UDB.

## Failure handling

| Result/evidence | Meaning | Operator action |
|---|---|---|
| `completed`, trace `created|duplicate` | Domain and trace authority durable | None |
| `failed|partial_failure|rejected` with a fault ref | Negative path linked to UDB | Inspect Trace and DebugCase; correct the owning dependency or policy |
| fault ref absent with `report_fault_occurrence_failed` in DLQ-0 | UDB delivery exhausted its bounded attempts | Restore Brain/UDB authority and rerun the idempotent job under operator policy |
| `partial_failure: trace_persistence_failed` | Domain work completed but mandatory Trace delivery exhausted attempts | Restore Brain Trace persistence and rerun/reconcile before closure |
| `conversation_provenance_mismatch` | Brain returned a record outside the requested tenant | Treat as a security incident; do not replay until tenant isolation is corrected |

DLQ-0 is a redacted operational fallback, not Execution Trace, UDB, Conversation
History, or a generic replay journal. External OTLP export is optional and cannot
change the synthesis result, Brain Trace, UDB, or domain authority.
