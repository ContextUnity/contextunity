# ContextBrain — Agent instructions

Knowledge layer: vector store, graph/memory handlers, Brain and Commerce gRPC services.

- **Entry**: `services/contextbrain/`; run service with `python -m contextbrain.service`.
- **Config**: use `contextbrain.core.config.Config.load()` / `get_core_config()` as single entry.
- **Tests**: `uv run --package contextbrain pytest`.
- **Docs ownership**:
  - canonical service reference: `services/contextbrain/contextbrain-fulldoc.md`
  - ecosystem docs/plans: `docs/`, `plans/`
  - when functionality changes: update `contextbrain-fulldoc.md`
- **Trackers**:
  - execution: `plans/execution_master_plan.md`
  - doc sync: `docs/documentation_alignment.md`
