# ContextView — Agent instructions

Frontend/control-plane layer: dashboard UI, admin gRPC service, analytics views.

- **Entry**: `services/contextview/`; Django UI + admin gRPC service.
- **Config**: use Django `config/settings.py` as single entry.
- **Tests**: run service tests (if present) and related integration tests from `tests/integration/`.
- **Docs ownership**:
  - canonical service reference: `services/contextview/contextview-fulldoc.md`
  - plans: `plans/view/`
  - when functionality changes: update `contextview-fulldoc.md`
- **Trackers**:
  - execution: `plans/execution_master_plan.md`
  - doc sync: `docs/documentation_alignment.md`
