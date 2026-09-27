# ContextCLI — Agent Instructions

Unified developer command-line interface for local service lifecycle orchestration, configurations management, and portable data migrations.

**Types & payloads:** [docs/architecture/type-boundaries.md](../../docs/architecture/type-boundaries.md)
**Code quality:** [docs/architecture/code-quality.md](../../docs/architecture/code-quality.md)

## Entry & verification

| Task | Command |
|------|---------|
| Workspace | `packages/cli/` |
| Types (cli scope) | `uv run basedpyright packages/cli/src --warnings` |
| Monorepo gate | `uv run basedpyright --project pyrightconfig.json --warnings` |

## Always-On Invariants

1. **No Business Logic**: CLI commands must act only as thin orchestration wrappers. Do not embed domain business logic here.
2. **Lazy Import Pattern**: Heavy dependencies (`brain`, `router`, `worker`, `forge`) must be imported lazily inside specific command handlers. Top-level imports are restricted to lightweight utilities like `typer` or `rich`.
3. **No Direct Database Queries**: Never execute raw SQL queries from the CLI. Delegate to the owning service SDK or storage abstraction.
4. **Configuration Safety**: All settings and paths must go through `contextunity.core.config`. No bare `os.getenv()`.
5. **CLI Structure**: Command entry points (e.g. `main.py`) must focus on routing and group registration. Delegate substantial command implementations to domain-specific modules in `commands/`.
6. **Fail-Closed Target Resolution**: Unresolved targets (such as unregistered `stack:*` patterns) must crash explicitly. Never silently fall back to defaults.

## Primary Skill Routing

Choose at most **1 primary skill** based on the target task:
- **Adding or modifying Typer commands** → approved architecture plan → `builder`
- **Implementing/verifying Python code & tests** → `tdd`
- **Python typing, config/CLI payloads, basedpyright** → type boundaries + `type-validation` + [`TESTS.md`](../../TESTS.md)
- **Debugging, traceback analysis, & fixing bugs** → `diagnose`
- **Configuration or env parsing** → Core invariants + type boundaries
- **File additions / structural updates** → Architecture Index refresh/query; never sync source into MemPalace

## Workflow Routing Table (Slash Commands)

- **Contract boundaries** → [type boundaries](../../docs/architecture/type-boundaries.md)
- **Documentation Standards** → [docs policy](../../docs/README.md)
