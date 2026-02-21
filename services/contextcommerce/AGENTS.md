# ContextCommerce — Agent instructions

Domain layer: Enterprise Django PIM, catalogue schemas, Harvester (supplier integrations), data enrichment loops, and product matching engine.

**License Context**: This service operates under the **Paid Commercial Enterprise Service 🔒**.

## Navigation & Entry
- **Workspace**: `services/contextcommerce/`
- **Application Execution**: standard Django commands (`uv run python manage.py runserver`).
- **Tests**: `uv run --package contextcommerce pytest` (set `DJANGO_SETTINGS_MODULE=config.settings` when needed).

## Architecture Context (Current Code State)
- **Django/Oscar Foundation (`src/catalogue/`)**: Overrides and extends `django-oscar` catalogue. Implements a Headless PIM architecture using Product, ProductClass, Category.
- **Harvester (`src/harvester/`)**: Connects to supplier feeds. Saves raw extracted data into `DealerProduct`, handling stock and price syncing independently of the canonical `Product` catalog.
- **AI Modules (`src/modules/`)**: Integrations for ContextRouter's Gardener, orchestrating the extraction of product characteristics and linking taxonomy.
- **MCP Server (`src/mcp/server.py`)**: A production-ready Model Context Protocol server exposing `search_products`, `get_dealer_product`, `link_products`, and `enrich_product_description` tools to AI clients directly (stdio or SSE).
- **Search (`src/search/`)**: Implements Postgres-native full-text search (`ProductSearchMixin`) replacing heavy backend dependencies.

## Documentation Strategy
When modifying or extending this service, update documentation strictly across these boundaries:
1. **Technical Specifications**: `services/contextcommerce/contextcommerce-fulldoc.md`. This details DB schema relations (e.g., `DealerProduct` vs `Product`), the 17 MCP Tools available, and module extensions.
2. **Public Website**: `docs/website/src/content/docs/commerce/`. For Enterprise marketing, architecture guides, and PIM feature announcements.
3. **Plans & Architecture**: `plans/commerce/` (Contains active plans like Harvester improvements, PUSH reverse channels).

## Rules specific to ContextCommerce
- **Strict Isolation**: `harvester` models (`DealerProduct`) must NEVER leak raw supplier names into public `catalogue` schemas directly without an explicit `Matching` confirmation step.
- Ensure any added commands or scripts load Django settings correctly via `os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")`.
- When dealing with multi-language (i18n), respect the `LocalProvider` approach configured in the project.


## AI Agent Rules (`rules/`)
ContextUnity uses strict AI assistant rules. You **MUST** review and adhere to the following rule files before modifying this service:
- `rules/global-rules.md` (General ContextUnity architecture and boundaries)
- `rules/contextcommerce-rules.md` (Specific constraints for the **contextcommerce** domain)
