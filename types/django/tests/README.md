# Django typing contract tests — layout

**No pytest modules live in this folder.** Contract tests run in host packages and the monorepo root.

Full decision matrix, wiring, and update triggers: **[../README.md](../README.md)** (sections *Test tiers*, *Decision matrix*, *When to update*).

## Quick map

| Layer | Location |
|-------|----------|
| Pyright (monorepo) | `uv run basedpyright --project pyrightconfig.json --warnings` |
| Tier A — import after `django.setup()` | `extensions/commerce/tests/test_django_imports.py` |
| Tier B — ORM / view / admin contracts | `extensions/commerce/tests/test_orm_contracts.py` |
| Tier C — `TypedModelAdmin` runtime subscript | `extensions/commerce/tests/test_django_typing_runtime.py` |
| L2 — no Django (JSON + static bypass) | `tests/test_commerce_contract_boundaries.py` |
| Host `typing.py` runtime | e.g. `extensions/commerce/src/contextunity/commerce/typing.py` |
| Partial pyright stub (exception) | `stubs/contextunity/commerce/catalogue/admin/mixins.pyi` |

When adding a new host (view, NSZU strict module), copy the **tier pattern** from commerce — not the files themselves — and keep tests beside that host's `tests/` directory.
