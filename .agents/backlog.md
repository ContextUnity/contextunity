# 📋 Task Backlog

Technical debt, improvements, and future work items discovered during development.

## Format

```markdown
## Tech Debt: <title>
Date discovered: <ISO date>
Location: <file:line or module>
Priority: low | medium | high
Status: open | in-progress | done
Description: ...
Suggested fix: ...
```

---

<!-- Add backlog items below this line -->

## Tech Debt: Duplicate AccessManager class (Brain ↔ Router)
Date discovered: 2026-03-18
Location: services/cu/brain/src/cu/brain/core/tokens.py:67, services/cu/router/src/cu/router/core/tokens.py:68
Priority: low
Status: won't fix
Description: Near-identical AccessManager dataclass in both services; both delegate to TokenBuilder. Logic is ~95% shared. However, AccessManager depends on service-specific `config.security.policies` — pulling it into contextcore would violate Core's "zero business logic" rule. ~80 lines of stable, rarely-changing code. Acceptable duplication.

## Tech Debt: Duplicate conversation history formatting (3 copies)
Date discovered: 2026-04-15
Location: platform_tools/router.py:_router_no_results_executor, rag_retrieval/generate.py:RAGStrategy._format_history, rag_retrieval/grounding.py:L142-161
Priority: low
Status: open
Description: Three copies of "format last N messages as `Role: content`" logic. Not a security issue, but violates DRY.
Suggested fix: Extract to `contextunity.router.cortex.utils.messages.format_conversation_history()` and reuse.

## Tech Debt: platform_tools/brain.py uses stdlib `logging` instead of `get_contextunit_logger`
Date discovered: 2026-04-15
Location: services/router/src/contextunity/router/cortex/graphs/compiler/platform_tools/brain.py:L11
Priority: medium
Status: done (2026-04-15)
Description: Pre-existing — all platform_tools files used `import logging` instead of `get_contextunit_logger`. Fixed in brain.py, shield.py, worker.py, zero.py, language.py.

## Tech Debt: SQL analytics validation is minimal
Date discovered: 2026-04-17
Location: services/router/src/contextunity/router/cortex/graphs/compiler/platform_tools/sql/helpers.py:208-219
Priority: low
Status: open
Description: `validate_sql_syntax()` only checks parentheses balance and empty IN(). LLM-generated SQL runs against READ-ONLY analytics replica so risk is contained, but validation could be stronger. Parameterized queries not practical for dynamic LLM SQL.
Suggested fix: Add keyword blocklist (DROP, TRUNCATE, ALTER, INSERT, UPDATE, DELETE) and length limit. Consider sqlglot AST validation.

## Tech Debt: Shield GetSecret missing path validation
Date discovered: 2026-04-17
Location: services/shield/src/contextunity/shield/service/shield_service.py:163-170
Priority: medium
Status: open
Description: `path` parameter in `GetSecret` is not validated for path traversal characters (`../`). Backend uses parameterized SQL so exploitation is unlikely, but defense-in-depth requires input sanitization.
Suggested fix: Validate path format: `re.fullmatch(r'[a-zA-Z0-9/_.-]+', path)` and reject `..` sequences.

## Tech Debt: Fetcher extraction from Commerce (Phase 2)
Date discovered: 2026-04-24
Location: extensions/commerce/src/contextunity/commerce/harvester/fetchers/
Priority: low
Status: open (deferred — no second consumer)
Description: 6 fetcher types (HTTP, IMAP, BasicAuth, ApiKey, FormLogin, CookieSession) are project-agnostic data acquisition infrastructure but live inside Commerce's harvester package. They work fine in Commerce for now. A standalone `router_file_download` platform tool was added to Router for LangGraph agent use. If other services need fetcher functionality, consider creating a shared base in Commerce that can be imported. Core MUST NOT contain file download logic — Core is kernel only (gRPC, types, tokens).
Suggested fix: Keep fetchers in Commerce. Router has its own standalone tool. Only extract to a shared lib if 3+ consumers emerge.

## Tech Debt: Harvest management command mixed concerns
Date discovered: 2026-04-24
Location: extensions/commerce/src/contextunity/commerce/harvester/management/commands/harvest.py
Priority: medium
Status: open
Description: The harvest management command mixes orchestration logic (fetch+transform loop), legacy adapter code, and raw SQL upserts in a single ~500-line file. Should be split into orchestration (stays in management command) vs persistence (dedicated `persistence.py` service module).
Suggested fix: Extract DB upsert logic to `harvester/persistence.py`, keep the management command as thin orchestration only.

## Tech Debt: Hardcoded absolute path in admin/sync.py
Date discovered: 2026-04-25
Location: extensions/commerce/src/contextunity/commerce/harvester/admin/sync.py:20
Priority: high
Status: open
Description: `sys.path.append("/home/oleksii/Projects/cu-projects/traverse")` — hardcoded absolute path to a developer's local machine. Platform Boundary violation + portability issue.
Suggested fix: Remove sys.path manipulation entirely; use Django's installed apps or PYTHONPATH env var.

## Tech Debt: Standard logging instead of get_context_unit_logger
Date discovered: 2026-04-25
Location: extensions/commerce/src/contextunity/commerce/harvester/ (all modules)
Priority: low
Status: open
Description: All harvester modules use `logging.getLogger(__name__)` instead of `get_context_unit_logger`. This prevents trace_id propagation and safe_log_value redaction.
Suggested fix: Migrate to `get_context_unit_logger` once the harvester is fully integrated with the ContextUnit runtime. Low priority — harvester runs as management command, not as a gRPC service.

## Tech Debt: Pre-existing supplier name leaks in management command docstrings
Date discovered: 2026-04-25
Location: extensions/commerce/src/contextunity/commerce/harvester/management/commands/harvest.py:8, normalize.py:9, sync_images.py:18
Priority: low
Status: open
Description: Docstrings reference specific project paths (`/path/to/traverse`) and supplier codes (`abris`, `gorgany`). The supplier codes as format examples are borderline acceptable, but project names should use generic placeholders.
Suggested fix: Replace `/path/to/traverse` with `/path/to/project` in Usage docstrings.

## Tech Debt: Currency-specific column names (price_retail_uah, price_sale_uah)
Date discovered: 2026-04-25
Location: extensions/commerce/src/contextunity/commerce/harvester/models/products.py:24-25, normalizer.py:87, product_save.py:107-108
Priority: medium
Status: open
Description: `DealerProduct` has `price_retail_uah` and `price_sale_uah` DB columns — the `_uah` suffix bakes Ukrainian Hryvnia into the schema. Functionally the columns hold "display-currency retail/sale price" regardless of project currency, but the naming is misleading for non-UAH deployments.
Suggested fix: Rename to `price_retail` / `price_sale` via migration + add an explicit `display_currency` field. Low urgency — the field is a generic decimal, no UAH-specific logic depends on the name. Requires coordinated migration across admin, normalizer, product_save, and tests.

## Feature: Commerce Currency Architecture & FX Conversion
Date discovered: 2026-04-25
Location: extensions/commerce (harvester + PIM)
Priority: high (next after stock migration)
Status: open
Description: |
  The harvester pipeline has no universal FX conversion. Suppliers send prices in USD/EUR/UAH
  and the system either stores them raw or relies on per-supplier hardcoded fx_rates in TOML.
  The `price_retail_uah` / `price_sale_uah` columns assume a single display currency.

  **Scope — three layers:**
  1. **Commerce Currency Model**: A `Currency` table (code, symbol, is_default, rate, updated_at).
     Evaluate Oscar's `oscar.apps.partner.models.StockRecord` currency field and
     `django-oscar-currency` / `django-money` for reuse vs. custom.
  2. **FX Conversion in Pipeline**: Generic transformer should auto-convert source currency
     to the project's default display currency using rates from the Currency table.
     Item-level `currencyId` (XML) or embedded-in-value currency (XLS "23,1 EUR") should
     resolve automatically without per-supplier fx_rates config.
  3. **price_retail / price_sale Refactoring**: Remove `_uah` suffix (see item above),
     add `display_currency` FK to Currency. Prices always stored in display currency;
     original source price/currency preserved in `params` JSONB.

  **Design requirements:**
  - Elegant, platform-level solution — not per-project hacks.
  - Rate source: manual admin entry initially, with a hook for automated rate feeds later.
  - Oscar integration: check if `oscar.core.prices.Price` or partner `StockRecord.price_currency`
    can be leveraged for the storefront side.
  - Multi-currency display: PIM should show prices in display currency with source currency reference.
Suggested fix: |
  1. Add `harvester_currency` model (code, name, symbol, rate_to_default, is_default, updated_at).
  2. Add `Currency` admin with manual rate editing.
  3. Refactor `normalizer.py` and `product_save.py` to resolve currency from Currency table.
  4. Update generic transformers (tabular + XML) to auto-convert using Currency rates.
  5. Rename `price_retail_uah` → `price_retail`, add `display_currency` FK.
  6. Evaluate Oscar's `django-oscar-currency` for storefront-side unification.

## Tech Debt: Triple graph validation duplication (Core + Router ×2)
Date discovered: 2026-04-27
Location: packages/core/manifest/router.py:162 (RouterGraph), services/router/service/payloads.py:186 (GraphConfig), services/router/service/payloads.py:249 (GraphEntry)
Priority: medium
Status: done (2026-04-27)
Description: `validate_template_shape()` validator is copy-pasted across 3 Pydantic models with near-identical logic (source_count check, inline guard, `local` deprecation, yaml: prefix, builtin override guard). Will diverge when new graph sources are added.
Resolution: Extracted `validate_graph_source_shape(...)` to `packages/core/src/contextunity/core/manifest/helpers.py` and reused it from Core `RouterGraph` and Router `GraphEntry`.

## Tech Debt: GraphEntry ≈ GraphConfig ~85% overlap
Date discovered: 2026-04-27
Location: services/router/service/payloads.py:150 (GraphConfig), services/router/service/payloads.py:213 (GraphEntry)
Priority: low
Status: done (2026-04-27)
Description: GraphConfig (inbound single-graph payload) and GraphEntry (multi-graph map entry) have ~85% field overlap. GraphEntry has extra `id`, `config_ref`, `router_callbacks`. Both have their own `validate_template_shape()`. GraphConfig may be a legacy artifact from single-graph era.
Resolution: Merged runtime registration on `GraphEntry`; `GraphConfig` remains only as a backward-compatible alias.

## Tech Debt: Bare tool refs accepted in RouterNode.tools
Date discovered: 2026-04-27
Location: packages/core/manifest/helpers.py:14 (TOOL_REF_RE), packages/core/manifest/router.py:76-83
Priority: low
Status: done (2026-04-27)
Description: `TOOL_REF_RE` made the `platform:`/`federated:` prefix optional for ambiguous tool references.
Resolution: Made `RouterNode.tools` require explicit `platform:` or `federated:` refs. `type: platform` node `tool_binding` may still use bare registered platform bindings because the node type disambiguates the source; `type: tool` requires `federated:*`.

## Tech Debt: Platform-bound tool nodes strip required platform scopes
Date discovered: 2026-04-27
Location: packages/core/src/contextunity/core/manifest/router.py:59, services/router/src/contextunity/router/cortex/compiler/node_factory.py:101/257, services/router/src/contextunity/router/cortex/secure_node.py:114, services/router/src/contextunity/router/cortex/compiler/node_executors/platform.py:104
Priority: high
Status: done (2026-04-28)
Description: Canonical v1alpha5 contract has three node types (`llm`, `agent`, `tool`); platform-vs-federated is selected by `tool_binding: platform:<name>` / `federated:<name>`. Current code drifted: schema/templates/tests still accept `type: platform` and bare platform bindings. Runtime also attenuates platform-bound tool nodes to `tool:<binding>` scopes while PlatformToolRegistry requires service scopes such as `router:execute` or `brain:read`, so compiled platform-bound tools fail. Platform executor reads the token from context but does not inject it into `state['__token__']`, while platform tool helpers require that key.
Resolution: Removed `platform` from Core/Router node type schemas/templates, routed all tool nodes by normalized `tool_binding`, made bare bindings platform shorthand, restricted federated registration to explicit `federated:*`, attenuated platform nodes to registry `required_scopes`, and injected the effective token into platform executor state. Added/updated schema/compiler/registry tests.

## Tech Debt: Local graph registration hides service config from validator
Date discovered: 2026-04-27
Location: services/router/src/contextunity/router/service/graph_registration.py:125
Priority: high
Status: done (2026-04-28)
Description: `_register_local_graph()` wraps graph config as `{\"config\": graph_config.config}`. `validate_manifest_security()` expects `services` at top level for platform dependency checks, so inline platform-bound tool graphs fail registration even when `services.brain.enabled=true` is present inside the graph config.
Resolution: `_register_local_graph()` now passes the canonical graph config dict directly; config resolution no longer relies on nested wrapper compatibility.
