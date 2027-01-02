---
title: "Brain diagnostics"
doc_type: guide
---

# Brain diagnostics

## Start and verify

```bash
contextbrain serve
uv run pytest services/brain/tests
```

Production startup requires `POSTGRES_DSN`. Local CLI mode instead provisions a
Brain process with the configured SQLite path.

Check the effective `BRAIN_SCHEMA` before running SQL. With `psql`, set the
schema explicitly for the diagnostic session and use current tables such as
`cells`, `cell_edges`, `synapses`, `embedding_jobs`, and `execution_traces`; do
not rely on table names copied from older phase notes.

```sql
SET search_path TO brain, public;
SELECT tenant_id, COUNT(*) FROM cells GROUP BY tenant_id ORDER BY tenant_id;
SELECT status, COUNT(*) FROM embedding_jobs GROUP BY status ORDER BY status;
SELECT tenant_id, COUNT(*) FROM execution_traces GROUP BY tenant_id ORDER BY tenant_id;
```

Replace `brain` with the configured schema. Tenant-scoped application behavior
must be tested through authenticated RPCs; an operator SQL session is not proof
that RLS request context is correct.

## Migration checks

Brain migrations use `services/brain/alembic.ini`. From the repository root:

```bash
uv run alembic -c services/brain/alembic.ini current
uv run alembic -c services/brain/alembic.ini upgrade head
```

Migrations and runtime resolve `POSTGRES_DSN`. Managed deployments provide the
same value through the `postgres_dsn` systemd credential.

`0001_brain_v1_canonical` is the only fresh-schema procedure. Its frozen catalog
uses vector dimension 768. Use `upgrade head` only for a clean target schema;
historical revision IDs, malformed ledgers, and empty ledgers beside existing
Brain objects fail before Brain DDL. An exact canonical ledger is accepted only
when the target schema matches the catalog artifact. Existing databases require
an explicit backup/rebuild or a separately authorized data-migration path; the
migration does not stamp or delete existing data. Do not create, alter, or
backfill `engram_view_indexes` or `engram_view_sections` by hand. The canonical
migration owns those disposable View tables with the complete Brain catalog.

## Engram View diagnostics

Check `engram_view.enabled` with `BRAIN_ENGRAM_VIEW_ENABLED`. The gate defaults
to `false`. If YAML and environment both set it, their boolean values must
agree; a conflict fails Brain startup.

A valid View has exact parent revision, source-hash, and content-hash pins.
Unavailable means Brain has no current valid JSON projection. Reads reject
stale or partial Views and leave rejected derived rows unchanged;
later permitted curation may replace it. Diagnose View reads through
authenticated Brain RPCs. Router separately authorizes a fresh canonical
Markdown read before its fallback and must not use stale content after a View
rejection.

## Bounded Trace and DebugCase inspection

Use the authenticated Brain surfaces; do not diagnose operator-visible Trace or
UDB state by querying SQLite/Postgres, Redis, or an observability exporter.

```bash
# Terminal Trace list/detail
contextunity agent traces --tenant <tenant> --json
contextunity agent trace <trace-uuid> --json

# UDB list, recurrence and bounded case history
contextunity debug cases --tenant <tenant> --limit 20 --json
contextunity debug cases --tenant <tenant> --recurring --json
contextunity debug cases --tenant <tenant> --trace-id <trace-uuid> --json
contextunity debug case <case-uuid> --tenant <tenant> --history-limit 20 --json

# Equivalent Forge operational command (single case)
contextunity-forge debug-case <case-uuid> --tenant <tenant> --history-limit 20 --json
```

List DebugCases with `contextunity debug cases`. The `contextunity-forge`
entrypoint dispatches only its registered operational subcommands
(`status`, `traces`, `debug-cases`, `debug-case`, `fault-spool-status`,
`fault-spool-records`, `memory`, `conversations`); any other argument starts the
Forge HTTP server.

Forge dashboard Trace detail links to the distinct tenant-scoped DebugCase view,
and DebugCase occurrences link back by typed Trace references. Brain validates
the exact tenant against the operator token. `status` is a canonical terminal
Trace filter. Trace storage accepts its canonical filters and rejects a
`service` filter. Brain unavailability is an error—there is no direct
storage, Redis, Langfuse, or OTel query fallback.

## Failure triage

- Startup configuration: provide `POSTGRES_DSN` or the `postgres_dsn` systemd
  credential; use local CLI mode for SQLite.
- Vector dimension mismatch: align embedding provider dimension and
  `PGVECTOR_DIM` before migration/startup.
- `UNAUTHENTICATED` or `PERMISSION_DENIED`: verify token signature, tenant,
  audience, and required scopes; do not disable interceptors.
- Local SQLite lock/contention: ensure only Brain opens the file. Forge and CLI
  must use the Brain gRPC endpoint.
