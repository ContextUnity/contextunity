# contextunity-types-django

Dev-only typing bundle for ContextUnity Django hosts. **Not a runtime package** — nothing here ships in production wheels or is imported at runtime.

| Path | Role |
|------|------|
| [`pyrightconfig.base.json`](pyrightconfig.base.json) | Strict basedpyright baseline shared by all Django hosts (Python 3.13, no `report*`: `"none"` overrides) |
| [`mypy.models.base.ini`](mypy.models.base.ini) | Shared mypy + `mypy_django_plugin` baseline for ORM model slices (local / pre-commit only) |
| [`scripts/mypy-models.sh`](scripts/mypy-models.sh) | Wrapper: `PYTHONPATH=… DJANGO_SETTINGS_MODULE=… ./scripts/mypy-models.sh <paths>` |
| [`stubs/`](stubs/) | Incremental third-party stub overrides (mostly Oscar for commerce) |
| [`templates/host_typing.py`](templates/host_typing.py) | Reference skeleton for host `typing.py` (copy/adapt, do not import) |
| [`tests/README.md`](tests/README.md) | Where host-side contract tests live (not in this folder) |

Runtime Protocols, request classes, admin generic bases, and domain TypedDicts stay in **each host** (e.g. `commerce.typing`, …).

---

## How to wire a host project

### Monorepo hosts (commerce, extensions)

Pyright is configured once at the repo root — [`pyrightconfig.json`](../../pyrightconfig.json) includes all services/extensions and sets `stubPath` + `executionEnvironments` per package. **Do not add per-host `pyrightconfig.json` inside the monorepo.**

```bash
uv run basedpyright --project pyrightconfig.json --warnings
```

**Baseline flags:** `typeCheckingMode: strict`, `reportMissingImports: error`, `reportMissingTypeStubs: false` (suppresses “install types-foo” noise for PyPI packages without `.pyi`; use targeted stubs under `stubs/` and `contextunity.core.narrowing` at boundaries instead).

Dev dependency (optional editable meta-package):

```toml
[tool.uv.sources]
contextunity-types-django = { path = "../../types/django", editable = true }
```

External Django host apps outside this monorepo may extend `pyrightconfig.base.json` on their own schedule — not part of the ContextUnity root gate.

### Dual checker (pyright + mypy models slice)

Django ORM modules with `if TYPE_CHECKING:` attribute blocks are checked by **mypy + django-stubs plugin**, not pyright (pyright treats `CharField` descriptors vs stub attrs as conflicts).

| Checker | Scope | Where |
|---------|-------|-------|
| **basedpyright** | Host app code (views, dashboard, tests); **exclude** model package paths | Local pre-commit / pre-push |
| **mypy** | ORM model paths only (`mypy.models.ini` per host) | Local pre-commit / pre-push |
| **CI** | **ruff + pytest only** — no pyright/mypy, no `types/django` checkout required (NSZU) |

**NSZU**

```bash
uv run basedpyright --project pyrightconfig.json --warnings
DJANGO_SETTINGS_MODULE=contextmed.settings uv run mypy --config-file mypy.models.ini src/core/models
```

`pyrightconfig.json` excludes `src/core/models/**`.

**Commerce** (monorepo pre-commit quality gate)

```bash
uv run basedpyright --project pyrightconfig.json --warnings
cd extensions/commerce && PYTHONPATH=src:. DJANGO_SETTINGS_MODULE=tests.settings_test uv run mypy --config-file mypy.models.ini \
  src/contextunity/commerce/catalogue/models.py src/contextunity/commerce/core/models.py
```

Root `pyrightconfig.json` excludes commerce `catalogue/models.py` and `core/models.py`.

Commerce mypy slice is **local-only** until the baseline reaches 0 errors (currently ~43 in catalogue); not wired into monorepo `quality-gate.sh` yet.

Copy [`mypy.models.base.ini`](mypy.models.base.ini) flags into host `mypy.models.ini`; set `[mypy.plugins.django-stubs] django_settings_module`.

### What hosts must provide themselves

| Asset | Location | Notes |
|-------|----------|-------|
| `typing.py` | host `src/.../typing.py` | Request types, optional `TypedModelAdmin` (see below) |
| Domain TypedDicts / JSON contracts | host modules | e.g. `commerce.core.types`, `dashboard.shared.contracts` |
| `pyrightconfig.json` | host root | Extends this baseline |
| Contract tests | host `tests/` | Tier A/B/C — see decision matrix below |

---

## Host `typing.py`

Start from [`templates/host_typing.py`](templates/host_typing.py): `PermissionUser`, `AuthenticatedHttpRequest`, `TemplateContext`.

### Request types (all strict Django hosts)

- **`PermissionUser`** — minimal `has_perm` Protocol for views.
- **`AuthenticatedHttpRequest`** — pick one style and stay consistent within the host:
  - **Class inheriting `HttpRequest`** (commerce) — good when middleware attaches attributes.
  - **`Protocol` with `user` + `GET`** — good when django-stubs `AbstractBaseUser` is needed on `user`.
- **`TemplateContext = dict[str, object]`** — render contexts are not `JsonDict`.

Commerce adds: `ContextUnitHttpRequest`, `StaffHttpRequest`, `HttpRequestWithBody`.

### Admin generics (only when using `TypedModelAdmin[Model]` under strict pyright)

Django runtime does **not** support `class X(admin.ModelAdmin[Product])` (`TypeError: not subscriptable`). django-stubs **does** model `ModelAdmin[T]` for pyright.

Commerce solves this in **one file** with `TYPE_CHECKING` / `else` in [`extensions/commerce/src/contextunity/commerce/typing.py`](../../extensions/commerce/src/contextunity/commerce/typing.py):

- **`TYPE_CHECKING` branch** — pyright sees `ModelAdmin[_ModelT]`, `ModelForm[_ModelT]`, …
- **`else` branch** — runtime classes inherit plain `ModelAdmin` + implement `__class_getitem__` returning `self`

Do **not** add a separate `.pyi` for host `typing.py` unless you have an exceptional third-party re-export seam (commerce uses one partial stub for `JazzminTranslatableAdmin` MRO only: `stubs/contextunity/commerce/catalogue/admin/mixins.pyi`).

---

## Test tiers (what basedpyright does *not* catch)

Static pyright validates annotations; it does **not** prove Django ORM JSON shapes, import-time `NameError`, or runtime subscript behaviour. Use layered pytest guards beside the host app.

```
Tier 0 — Pyright only          Host pyrightconfig + optional full-package scan
Tier A — Django import         Modules import after django.setup() (no NameError, no bad re-exports)
Tier B — ORM / view contracts  Live DB: JSON fields, helpers, forms match TypedDict / narrowing
Tier C — Typing runtime        TypedModelAdmin[Model] subscript works at import/runtime
L2   — Pure-Python boundaries  Monorepo tests without Django (JsonValue, static bypass scan)
Guard script — Pyright regression  Fixed list of files must stay at 0 errors after stub changes
```

### Decision matrix — which tests to add where

| Situation | Add | Where | CI today |
|-----------|-----|-------|----------|
| Host extends root `pyrightconfig.json` | Tier **0**: `uv run basedpyright --project pyrightconfig.json --warnings` | monorepo root | **local pre-commit** (not CI) |
| ORM models with `TYPE_CHECKING` attrs | **mypy** slice: host `mypy.models.ini` + `src/.../models` | NSZU / commerce | **local pre-push** (not CI) |
| Module reaches **0 pyright errors** | Add path to Tier **A** import list + L2 guard paths | `test_django_imports.py` + `test_commerce_contract_boundaries.py` | contract job |
| Module uses **JSONField / TypedDict / narrowing** on ORM or views | Tier **B** ORM contract tests | host `tests/test_orm_contracts.py` + fixtures in `conftest.py` + minimal `settings_test.py` | commerce Tier A/B job |
| Host `typing.py` defines **`TypedModelAdmin` / `TypedModelForm`** | Tier **C** runtime subscript test | host `tests/test_django_typing_runtime.py` | commerce (with Tier B) |
| Host has **L2 TypedDict modules** importable without Django | Import guard + optional JSON roundtrip tests | monorepo `tests/test_*_contract_boundaries.py` | `test_commerce_contract_boundaries.py` |
| Guard modules must not use **`# pyright: ignore` / `cast` / `Any`** | Static bypass scan parametrized over guard paths | monorepo contract boundaries test | commerce |
| **NSZU dashboard** strict typing on a view module (future) | Copy commerce pattern: guard list → Tier A → Tier B for that module | `projects/nszu/tests/` | not wired yet |
| **Forge dashboard** typing | Not a Django host; use Starlette/GridViewSpec tests under Forge instead of Django stubs | `services/forge/tests/` | forge tests |
| Third-party **grid/table types** | Fix upstream in `grid-view-spec`; import `grid_view_spec.types` at runtime | upstream package | — |

### Reference implementation (commerce)

| Tier | File | Purpose |
|------|------|---------|
| 0 | root `pyrightconfig.json` | All packages + django stubPath |
| A | `extensions/commerce/tests/test_django_imports.py` | `GUARD_MODULES` import after setup |
| B | `extensions/commerce/tests/test_orm_contracts.py` | ORM JSON, view helpers, admin forms — 1:1 with guard list |
| B setup | `extensions/commerce/tests/settings_test.py`, `conftest.py` | Minimal Oscar + SQLite; `django_db_use_migrations=False` |
| C | `extensions/commerce/tests/test_django_typing_runtime.py` | `TypedModelAdmin[object] is TypedModelAdmin` |
| L2 | `tests/test_commerce_contract_boundaries.py` | Pure imports + JSON samples + no static bypass in guard files |

When a commerce module is promoted to the guard list, update **all three** in lockstep:

1. `extensions/commerce/tests/test_django_imports.py` → `GUARD_MODULES`
2. `tests/test_commerce_contract_boundaries.py` → `PYRIGHT_GUARD_REL_PATHS`
3. `extensions/commerce/tests/test_orm_contracts.py` → new test class for that module

### NSZU / view (current state)

| Host | `types/django` wired | `typing.py` | Tier A/B/C | Notes |
|------|---------------------|-------------|------------|-------|
| **commerce** | yes | full + admin generics | A + B + C + L2 + guard | Reference |
| **view** | yes | request types only | none | `admin.ModelAdmin` without generics |
| **NSZU** | yes (editable dep) | `dashboard/typing.py` | none for typing guards | Has dashboard contract tests (`test_contracts.py`); not yet tied to pyright guard list |
| **traverse** | hosts commerce | — | via commerce tests | No separate `typing.py` |

---

## When to update `types/django`

| Trigger | Action |
|---------|--------|
| Stricter pyright rule for all Django hosts | Edit `pyrightconfig.base.json`; fix regressions per host |
| Commerce imports new **Oscar** symbol with pyright errors | Add minimal stub under `stubs/oscar/…` mirroring import path ([`stubs/README.md`](stubs/README.md)) |
| Commerce imports **Wagtail** symbol | Prefer runtime types (`py.typed`); **do not** add Wagtail stubs here — they override real annotations and break admin |
| New **django** / **huey** gap shared across hosts | Add targeted stub; **never** stub **psycopg v3** (has `py.typed`) or `stubs/django/__init__.pyi` / broad `django/contrib/admin/*.pyi` |
| Commerce module newly at **0 errors** | Append to commerce Tier A/B/L2 lists (see above) |
| Host adds **`TypedModelAdmin`** pattern | Document in host `typing.py`; add Tier C test in host tests (copy commerce) |
| `host_typing.py` template changes | Update template + sync docs in host READMEs; do not force identical request types across hosts |
| Version bump / packaging | `types/django/pyproject.toml` — still `packages = []` (no importable runtime) |

After **any** change under `stubs/` or shared baseline:

```bash
uv run basedpyright --project pyrightconfig.json --warnings
cd extensions/commerce && uv run pytest tests/test_django_imports.py tests/test_orm_contracts.py tests/test_django_typing_runtime.py -q
uv run pytest tests/test_commerce_contract_boundaries.py -q
```

Full checklist also in [docs/architecture/type-boundaries.md §8.1–§9](../../docs/architecture/type-boundaries.md).

---

## Stub policy (summary)

| Package | Stub here? | Why |
|---------|------------|-----|
| **Oscar** | Yes — incremental under `stubs/oscar/` | Untyped at runtime |
| **Wagtail** | **No** | Ships typed surface; local stubs cause MRO/`Meta` conflicts |
| **wagtail_localize** | Only when strict-typing `commerce/core/translators.py` | Deferred until needed |
| **grid-view-spec** | **No** | Import runtime types from `grid_view_spec.types`; fix gaps upstream |
| **django** core | **Avoid** | Use django-stubs; partial overrides break commerce admin |
| **Host `contextunity.*`** | Rare partial stubs only | e.g. commerce `mixins.pyi` for multiple inheritance MRO |

Inventory: [`stubs/README.md`](stubs/README.md).

---

## Anti-patterns

- Importing `contextunity.types.django` (or this package) **at runtime** in host apps.
- Putting runtime admin bases in `types/django/` — they belong in host `typing.py`.
- Duplicating `JsonDict` / `JsonValue` — use `contextunity.core.types`.
- Centralizing page/API payload TypedDicts in `types/django` — keep them in the host.
- Adding guard modules before they reach **0 pyright errors** — guard is regression-only, not a wish list.
- Using `# pyright: ignore`, `cast()`, or `Any` in guard-listed modules — blocked by `test_commerce_contract_boundaries.py`.

---

## Related docs

- [types/README.md](../README.md) — dev typing layout at monorepo root
- [extensions/commerce/AGENTS.md](../../extensions/commerce/AGENTS.md) — commerce verification commands
- [ContextUnity ACDD contract boundaries](../../.agents/skills/contextunity-acdd/references/contract-boundaries.md) — run the named guard after stub changes
- [docs/architecture/type-boundaries.md §8.1](../../docs/architecture/type-boundaries.md) — runtime regression guards
