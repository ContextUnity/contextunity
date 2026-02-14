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
  - plans: `plans/readme.md`
  - doc sync: `plans/documentation_alignment_matrix.md`
