# ContextUnity Types — Django baseline

Dev-only pyright config (`pyrightconfig.base.json`) and `stubs/`. **No runtime Python package.**

Host apps (commerce, view, NSZU) extend this baseline and keep local Protocols in their own `typing.py`.

| Task | Command / doc |
|------|----------------|
| Wire host, test tiers, when to update stubs | [README.md](README.md) |
| Pyright after stub changes | `uv run basedpyright --project pyrightconfig.json --warnings` (repo root) |
| Commerce Tier A/B/C tests | `cd extensions/commerce && uv run pytest tests/test_django_imports.py tests/test_orm_contracts.py tests/test_django_typing_runtime.py -q` |
