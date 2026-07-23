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
3. **No Direct Database Queries**: Never execute raw SQL queries from the CLI. Always delegate to the appropriate storage abstractions (`SqliteBrainStore` or `BrainPortableArchiveWriter`).
4. **Configuration Safety**: All settings and paths must go through `contextunity.core.config`. No bare `os.getenv()`.
5. **CLI Size Constraints**: Command definition modules (e.g. `main.py`) must remain under 400 lines. If a command handler grows, delegate to CLI subcommands in `commands/`.
6. **Fail-Closed Target Resolution**: Unresolved targets (such as unregistered `stack:*` patterns) must crash explicitly. Never silently fall back to defaults.

## Primary Skill Routing

Choose at most **1 primary skill** based on the target task:
- **Adding or modifying Typer commands** → `contextunity-acdd`
- **Implementing/verifying Python code & tests** → `tdd`
- **Python typing, config/CLI payloads, basedpyright** → **`contextunity-acdd`** (primary) → **`type-validation`**
- **Debugging, traceback analysis, & fixing bugs** → `diagnose`
- **Configuration or env parsing** → `core-contract-change`
- **File additions / structural updates** → Architecture Index refresh/query; never sync source into MemPalace

## Workflow Routing Table (Slash Commands)

- **Contract boundaries** → [contract-boundaries reference](../../.agents/skills/contextunity-acdd/references/contract-boundaries.md)
- **Documentation Standards** → [/documentation-standard](../../.agents/skills/contextunity-acdd/references/documentation.md)
