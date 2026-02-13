# ContextCommerce — Agent instructions

Domain layer: Django PIM, harvester, wiki, catalogue, and commerce workflows.

- **Entry**: `services/contextcommerce/`; Django app via `manage.py`.
- **Config**: read settings only through Django `config.settings` (single entry).
- **Tests**: `uv run --package contextcommerce pytest` (set `DJANGO_SETTINGS_MODULE=config.settings` when needed).
- **Docs ownership**:
  - doc site: `docs/commerce/`
  - canonical service reference: `services/contextcommerce/contextcommerce-fulldoc.md`
  - plans: `plans/commerce/`
  - when functionality changes: update `contextcommerce-fulldoc.md`
- **Trackers**:
  - execution: `plans/execution_master_plan.md`
  - doc sync: `docs/documentation_alignment.md`
