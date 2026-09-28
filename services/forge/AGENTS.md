# ContextForge

Forge provides the dashboard and operational CLI.

Read [type boundaries](../../docs/architecture/type-boundaries.md), [operator auth](../../docs/reference/operator-auth.md), and monorepo [AGENTS.md](../../AGENTS.md).

## Commands

Run from `services/forge/` unless noted.

| Need | Command |
|---|---|
| Run | `mise run forge` |
| Tests | [`TESTS.md`](../../TESTS.md) |
| Lint | `mise run lint` |
| Types | from monorepo root: `uv run basedpyright services/forge/src/contextunity/forge --warnings` |

Apply the monorepo writable-UV-cache and direct-heavy-gate rules.

## Invariants

- Run the Forge dashboard on its configured HTTP endpoint.
- Use `ForgeConfig` / `get_config()`, Core exceptions, and Core token utilities.
- Forge never mints operator tokens or reads Brain SQL directly.

## Routes

| Trigger | Route |
|---|---|
| Dashboard or CLI feature | approved architecture plan → `builder` |
| Typing or gRPC seam | type boundaries + `type-validation` + [`TESTS.md`](../../TESTS.md) |
| Security | `security-implementation` |
| Debugging | `diagnose` |
