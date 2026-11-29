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

Apply the monorepo writable-UV-cache and direct-heavy-gate rules in [`TESTS.md`](../../TESTS.md).

## Invariants

- Run the Forge dashboard on its configured HTTP endpoint.
- Use `ForgeConfig` / `get_config()`, Core exceptions, `contextunity.core.pricing`, and Core token utilities.
- Forge never mints operator tokens, imports Router modules, or reads Brain SQL directly.

## Routes

| Trigger | Route |
|---|---|
| Dashboard or CLI feature | `contract-planning` + `code-quality` |
| Typing or gRPC seam | [type boundaries](../../docs/architecture/type-boundaries.md) + `core-contract-change` + [`TESTS.md`](../../TESTS.md) |
| Security | `security-implementation` |
| Defect fixes / tests | `close-review-findings` / `test-suite-rules` |
