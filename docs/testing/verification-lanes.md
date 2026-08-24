# Verification Lanes

Run the smallest deterministic proof first from the repository root:

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest <target> -q --tb=line
```

On failure, rerun that same target once with `--lf -q --tb=short`, then repair
the owning boundary. Do not start with verbose or full-monorepo pytest.

| Lane | Scope | Proof |
|---|---|---|
| Focused | One seam or changed module | Success, rejection, gate-off, and regression |
| Compositional | Shared wire, storage/export, auth/config, or cross-service path | Producer through strict consumer and readback |
| PATH L | Local CLI, unit, in-process | SQLite/Huey behavior only |
| PATH T | Production-like Compose | Postgres/Redis/Temporal/service topology |
| Live PostgreSQL | Durable storage, SQL/schema, RLS | Real DSN, intended principal, rollback, and readback |
| Release | Stable intended diff | `./scripts/hooks/pre-push` outer exit code |

One public contract spans PATH L and PATH T. Claim only the lane that ran. Use
`CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push` for durable storage, migration,
transaction, or RLS claims; required skips fail that gate. Run the affected
component suites, Ruff, BasedPyright, and architecture conformance after the
focused proof passes.
