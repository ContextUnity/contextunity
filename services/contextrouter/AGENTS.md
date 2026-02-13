# ContextRouter — Agent instructions

Gateway layer: dispatcher, RAG orchestration, tool routing, and sub-agent spawning.

- **Entry**: `services/contextrouter/`; serve with `contextrouter serve`.
- **Config**: use `contextrouter.core.config.Config.load()` / `get_core_config()` as single entry.
- **Security boundary**: enforce `ContextToken` checks at gRPC boundary and service providers.
- **Tests**: `uv run --package contextrouter pytest`.
- **Docs ownership**:
  - canonical service reference: `services/contextrouter/contextrouter-fulldoc.md`
  - doc site: `docs/router/`
  - plans: `plans/router/`
  - when functionality changes: update `contextrouter-fulldoc.md`
- **Trackers**:
  - execution: `plans/execution_master_plan.md`
  - doc sync: `docs/documentation_alignment.md`
