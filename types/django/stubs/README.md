# Dev-only partial stubs for Oscar (untyped) and cross-host seams.

**Wagtail:** use runtime package types — do not stub here (conflicts with built-in annotations).

**psycopg (v3):** use the installed package — it ships `py.typed`. **Do not** add stubs under `psycopg/`; partial stubs shadow official types and break brain/router/rag postgres typing.

**psycopg2:** minimal stub in `psycopg2/` only for commerce harvester sync helpers (`extras.execute_batch`, etc.).

**wagtail_localize:** add under `wagtail_localize/` only when commerce translators need it (not started).

## Oscar (`oscar/`)

Partial stubs for django-oscar modules imported by `extensions/commerce`. Extend only what commerce references; no `Any`, `cast`, or `# pyright: ignore`.

| Module | Symbols / purpose |
|--------|-------------------|
| `oscar.core.loading` | `get_model` (catalogue + partner overloads), `get_class` |
| `oscar.core.application` | `OscarConfig`, `ready`, `get_urls`, `post_process_urls` |
| `oscar.apps.catalogue.abstract_models` | `AbstractCategory`, `AbstractProduct`, `AbstractProductClass`, `AbstractProductAttribute`, `AbstractProductAttributeValue`, `AbstractAttributeOptionGroup`, `AbstractAttributeOption` |
| `oscar.apps.catalogue.models` | `Category`, `Product`, `ProductClass`, `ProductAttribute`, `ProductAttributeValue`, `AttributeOptionGroup`, `AttributeOption`, `ProductImage` |
| `oscar.apps.catalogue.apps` | `CatalogueConfig` |
| `oscar.apps.catalogue.views` | `ProductDetailView` |
| `oscar.apps.partner.abstract_models` | `AbstractPartner`, `AbstractStockRecord` |
| `oscar.apps.partner.models` | `Partner`, `StockRecord` |

### Not stubbed (commerce gaps)

- `oscar.test.factories` — used in `catalogue/tests.py` (excluded from commerce pyright `include`)
- `oscar.core.validators`, `oscar.models.fields`, `oscar.utils.models`, `oscar.checks` — migrations only (excluded)
- `oscar.apps.address.*` — pulled in by partner at runtime; no direct commerce imports
- Other Oscar apps (`customer`, `basket`, `order`, …) — no `from oscar` imports in commerce `src/`
