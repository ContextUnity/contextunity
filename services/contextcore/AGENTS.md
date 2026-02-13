# ContextCore — Agent instructions

Kernel layer: shared types, gRPC contracts (ContextUnit), token primitives, telemetry helpers.

- **Entry**: `services/contextcore/`; proto contracts in `services/contextcore/protos/`.
- **Config**: use `contextcore` config helpers; do not add service runtime config here.
- **Tests**: `uv run --package contextcore pytest`.
- **Docs ownership**:
  - canonical service reference: `services/contextcore/contextcore-fulldoc.md`
  - doc site: `docs/core/`
  - when functionality changes: update `contextcore-fulldoc.md`
- **Trackers**:
  - execution: `plans/execution_master_plan.md`
  - doc sync: `docs/documentation_alignment.md`
