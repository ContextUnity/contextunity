# ContextForge

Forge provides dashboards, Lab tooling, documentation/Code Map jobs, and FastMCP.

Read [type boundaries](../../docs/architecture/type-boundaries.md), [operator auth](../../docs/reference/operator-auth.md), and monorepo [AGENTS.md](../../AGENTS.md).

## Commands

Run from `services/forge/` unless noted.

| Need | Command |
|---|---|
| Run | `mise run forge` |
| MCP | `mise run mcp` |
| Tests | `mise run test` or `uv run pytest tests/` |
| Lint | `mise run lint` |
| Types | from monorepo root: `uv run basedpyright services/forge/src/contextunity/forge --warnings` |

Apply the monorepo writable-UV-cache and direct-heavy-gate rules.

## Invariants

- Run ASGI (`8300`) and MCP (`8301`) as separate processes.
- Use `ForgeConfig` / `get_config()`, Core exceptions, and Core token utilities.
- Forge never mints operator tokens, reads Brain SQL directly, or exposes MCP on an untrusted interface.
- Brain documentation reads use Admin gRPC under `_doc`; MCP documentation tools never discover or ingest repository files.
- Documentation and Code Map maintenance returns durable jobs. Preserve source revision, Brain lease, bounded queue state, and single-writer Brain admission.

## Routes

| Trigger | Route |
|---|---|
| Dashboard, MCP, CLI feature | approved architecture plan → `builder` |
| Scaffold/structural work | Code Map refresh/query |
| Typing or gRPC seam | type boundaries + `type-validation` + verification lanes |
| Security | `security-implementation` |
| Debugging | `diagnose` |
