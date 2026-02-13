# ContextWorker — Agent instructions

Action layer: Temporal job runner, sub-agent execution, and Worker gRPC API.

- **Entry**: `services/contextworker/`; serve with `python -m contextworker.service`.
- **Config**: use `contextworker.config.get_config()` as single entry.
- **Tests**: `uv run --package contextworker pytest`.
- **Docs ownership**:
  - doc site: `docs/worker/`
  - plans: `plans/worker/`, `plans/net/`
  - canonical service reference: `services/contextworker/contextworker-fulldoc.md`
  - when functionality changes: update `contextworker-fulldoc.md`
- **Trackers**:
  - execution: `plans/execution_master_plan.md`
  - doc sync: `docs/documentation_alignment.md`
