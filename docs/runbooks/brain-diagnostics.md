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
`cells`, `cell_edges`, `taxonomy_nodes`, `synapses`, `embedding_jobs`, and
`execution_traces`; do not rely on table names copied from older phase notes.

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

The migration environment accepts the canonical service DSN. Legacy migration
aliases may exist for compatibility, but service documentation and deployment
configuration should use `POSTGRES_DSN`.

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

# Equivalent Forge operational commands
contextunity-forge debug-cases --tenant <tenant> --limit 20 --json
contextunity-forge debug-case <case-uuid> --tenant <tenant> --history-limit 20 --json
```

Forge dashboard Trace detail links to the distinct tenant-scoped DebugCase view,
and DebugCase occurrences link back by typed Trace references. Brain validates
the exact tenant against the operator token. `status` is a canonical terminal
Trace filter; `service` is intentionally rejected because Trace storage has no
canonical service column. Brain unavailability is an error—there is no direct
storage, Redis, Langfuse, or OTel query fallback.

## Failure triage

- Startup rejects missing `POSTGRES_DSN`: the production path is correctly
  failing closed; use local CLI mode for SQLite.
- Vector dimension mismatch: align embedding provider dimension and
  `PGVECTOR_DIM` before migration/startup.
- `UNAUTHENTICATED` or `PERMISSION_DENIED`: verify token signature, tenant,
  audience, and required scopes; do not disable interceptors.
- Local SQLite lock/contention: ensure only Brain opens the file. Forge/CLI/MCP
  must use the Brain gRPC endpoint.
