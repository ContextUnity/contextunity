# ContextCLI — Agent Instructions

Unified developer command-line interface for local service lifecycle orchestration, configurations management, and portable data migrations.

## Always-On Invariants

1. **No Business Logic**: CLI commands must act only as thin orchestration wrappers. Do not embed domain business logic here.
2. **Lazy Import Pattern**: Heavy dependencies (`brain`, `router`, `worker`, `view`) must be imported lazily inside specific command handlers. Top-level imports are restricted to lightweight utilities like `typer` or `rich`.
3. **No Direct Database Queries**: Never execute raw SQL queries from the CLI. Always delegate to the appropriate storage abstractions (`SqliteVecStorageBackend` or `BrainPortableArchiveWriter`).
4. **Configuration Safety**: All settings and paths must go through `contextunity.core.config`. No bare `os.getenv()`.
5. **CLI Size Constraints**: Command definition modules (e.g. `main.py`) must remain under 400 lines. If a command handler grows, delegate to CLI subcommands in `commands/`.
6. **Fail-Closed Target Resolution**: Unresolved targets (such as unregistered `stack:*` patterns) must crash explicitly. Never silently fall back to defaults.

## Primary Skill Routing

Choose at most **1 primary skill** based on the target task:
- **Adding or modifying Typer commands** → `acdd-feature-development`
- **Implementing/verifying Python code & tests** → `tdd`
- **Python typing, schema validation, & Pydantic models** → `type-validation`
- **Debugging, traceback analysis, & fixing bugs** → `diagnose`
- **Configuration or env parsing** → `core-contract-change`
- **File additions / structural updates** → `mempalace-files-changed`

## Workflow Routing Table (Slash Commands)

- **Documentation Standards** → [/documentation-standard](file:///.agents/workflows/documentation-standard.md)
