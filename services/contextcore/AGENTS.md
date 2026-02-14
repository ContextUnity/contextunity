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
  - plans: `plans/readme.md`
  - doc sync: `plans/documentation_alignment_matrix.md`
