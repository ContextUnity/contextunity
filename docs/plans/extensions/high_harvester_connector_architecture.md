# Harvester & Connector Architectural Separation
**Initiative**: Extensions / Commerce / Core
**Priority**: High
**Status**: 📋 Planning

## 1. Context & Goal

The Traverse refactoring exposed a fundamental architectural confusion: **who owns what** between the platform (Commerce) and projects (Traverse).

### Current State (The Mess)
```
extensions/commerce/harvester/
├── fetchers/         # 6 fetcher types (HTTP, IMAP, BasicAuth, etc.) — PROJECT-AGNOSTIC
├── transformers/     # Generic format-based (xlsx, yml) — PROJECT-AGNOSTIC
├── base.py           # BaseFetcher, BaseTransformer ABCs
├── registry.py       # Registry (class-level, decorator-based)
├── config.py         # SupplierConfig loading from TOML
├── models/           # DealerProduct, Dealer, ImportRaw, etc. — PIM-SPECIFIC
├── normalizer.py     # Gardener/NER — PIM-SPECIFIC
├── management/       # harvest command — mixes orchestration + DB writes
└── transform_utils.py # Helpers (safe_float, parse_stock_qty) — GENERIC

cu-projects/traverse/
├── suppliers/        # 15 project-specific transformers — PROJECT-SPECIFIC
└── connectors/horoshop/  # API client + 11 sync modules — PROJECT-SPECIFIC
```

**Problems:**
1. **Fetchers are project-agnostic infrastructure** (download a file via HTTP/IMAP/auth) but live inside Commerce's `harvester/`. Other services (Router, Worker) can't reuse them without depending on Commerce.
2. **BaseConnector is too abstract** — it says `sync(operation)` but Horoshop has 8 distinct sync types (categories, brands, products, references, templates, technologies, attributes, tech-to-product links). The current ABC doesn't accommodate async operations or mixed sync/async patterns.
3. **Horoshop has its own SyncResult dataclass** that duplicates Commerce's Pydantic SyncResult, but with different semantics (errors is `list[str]` vs `int`).
4. **The harvest management command** mixes orchestration logic, legacy adapter code, and raw SQL upserts — 500 lines of mixed concerns.
5. **transform_utils** is used by both Commerce (normalizer) and project suppliers — it's correctly generic, but lives alongside PIM-specific models.

### What We Want
A clear 3-layer separation:

```
Layer 1: Data Acquisition (project-agnostic, reusable by any service)
    → BaseFetcher, HttpFetcher, ImapFetcher, BasicAuthFetcher, etc.
    → Could live in core or a thin "ingest" package

Layer 2: Commerce PIM (extension-specific)
    → BaseTransformer, Registry, DealerProduct models
    → BaseConnector, SyncResult, ConnectorRegistry
    → transform_utils, normalizer, gardener

Layer 3: Project Logic (project-specific)
    → Traverse suppliers (15 transformers)
    → Traverse Horoshop connector
```

### Rationale
- **Fetchers in Core/Router** → any graph node can "download file via basic auth" without depending on Commerce
- **Solid BaseConnector** → Horoshop (and future Shopify/WooCommerce) have a real contract to implement
- **Project suppliers** stay in Traverse → they're business logic, not platform

## 2. Boundaries & Invariants

- **No breaking changes** to existing supplier transformers — they already use `contextunity.commerce.harvester.*` imports
- **BaseConnector must accommodate async** — Horoshop uses async for categories/brands, sync for products
- **SyncResult must be unified** — one model, not two
- **Fetchers must remain zero-Django** — they don't need Django ORM, they download files
- **transform_utils stay in Commerce** — they operate on product/price domain concepts

## 3. Proposed Changes

### Phase 1: Harden BaseConnector (Commerce)

Right now `BaseConnector` has 3 abstract methods that don't match real-world usage. Horoshop has 8 sync operations, some async, some sync, with different parameters.

**Proposed BaseConnector v2:**

```python
class BaseConnector(ABC):
    connector_name: str = ""

    @abstractmethod
    def get_sync_operations(self) -> list[str]:
        """Available sync operations (e.g. ['categories', 'products'])."""

    def sync(self, operation: str, **kwargs) -> SyncResult:
        """Dispatch a sync operation by name. Default: calls sync_{operation}()."""
        method = getattr(self, f"sync_{operation}", None)
        if method is None:
            raise NotImplementedError(f"No sync_{operation}() on {self.__class__.__name__}")
        return method(**kwargs)

    def sync_all(self, operations: list[str] | None = None, **kwargs) -> dict[str, SyncResult]:
        """Run all (or specified) sync operations in order."""
        ops = operations or self.get_sync_operations()
        return {op: self.sync(op, **kwargs) for op in ops}

    async def async_sync(self, operation: str, **kwargs) -> SyncResult:
        """Async dispatch. Default: calls async_sync_{operation}() or wraps sync()."""
        method = getattr(self, f"async_sync_{operation}", None)
        if method:
            return await method(**kwargs)
        import asyncio
        return await asyncio.to_thread(self.sync, operation, **kwargs)
```

**SyncResult v2** — merge Horoshop's `errors: list[str]` with Commerce's `errors: int`:

```python
class SyncResult(BaseModel):
    entity: str
    created: int = 0
    updated: int = 0
    skipped: int = 0
    error_count: int = 0
    error_messages: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)

    @computed_field
    @property
    def success(self) -> bool:
        return self.error_count == 0
```

#### Files to modify
- [MODIFY] [base.py](file:///home/oleksii/Projects/contextunity/extensions/commerce/src/contextunity/commerce/connectors/base.py) — BaseConnector v2 + SyncResult v2
- [MODIFY] [registry.py](file:///home/oleksii/Projects/contextunity/extensions/commerce/src/contextunity/commerce/connectors/registry.py) — update docstrings

#### Traverse adapter
- [MODIFY] [connector.py](file:///home/oleksii/Projects/cu-projects/traverse/src/traverse/connectors/horoshop/connector.py) — extend BaseConnector, implement get_sync_operations(), sync_{op}() methods
- [DELETE] [utils.py](file:///home/oleksii/Projects/cu-projects/traverse/src/traverse/connectors/horoshop/utils.py) — SyncResult → use Commerce's, keep slug helpers

### Phase 2: Fetcher Extraction to Core (Deferred — Design Only)

> [!IMPORTANT]
> This phase documents the **target architecture** but doesn't execute it yet. The fetchers work fine in Commerce today. Extraction to Core/Router should happen when a second consumer (e.g., Router graph node for file ingestion) actually needs them.

**Target location**: `packages/core/src/contextunity/core/ingest/`

```
core/ingest/
├── __init__.py
├── base.py           # BaseFetcher ABC (from commerce/harvester/base.py)
├── http.py           # HttpFetcher
├── basic_auth.py     # BasicAuthFetcher
├── api_key.py        # ApiKeyFetcher
├── form_login.py     # FormLoginFetcher
├── cookie_session.py # CookieSessionFetcher
├── imap.py           # ImapFetcher
└── registry.py       # FetcherRegistry (class-level)
```

Commerce would then re-export: `from contextunity.core.ingest import BaseFetcher, HttpFetcher, ...`

**Why defer**: No second consumer yet. Moving code creates import churn without immediate value. When Router needs "download file via basic auth" for a graph tool, we execute this phase.

### Phase 3: Clean up Commerce Harvester Internals

Once Phase 1 is done and the connector boundary is solid:

- [x] **harvest management command** — logged as tech debt in `.agents/backlog.md`
- [x] **normalizer.py** — stays as-is (it's PIM-specific, talks to Gardener/NER)
- [x] **transform_utils.py** — stays as-is (generic helpers, used by both platform and project transformers)

## 4. Execution Steps (Embedded ToDo)

### Phase 1: Harden BaseConnector & Integrate Horoshop

- [x] **1.1** Update `BaseConnector` with dispatch pattern (`sync_{operation}()`) and async support
- [x] **1.2** Update `SyncResult` to merge error semantics (`error_count` + `error_messages`) + added `SyncResultBuilder`
- [x] **1.3** Update `ConnectorRegistry` docstrings + `__init__.py` exports
- [x] **1.4** Update Commerce connector tests — 22 tests (was 13), all pass
- [x] **1.5** Make `HoroshopConnector` extend `BaseConnector`
  - Mapped 8 operations → `sync_categories`, `sync_brands`, `sync_technologies`, `sync_references`, `sync_templates`, `sync_products`, `sync_product_attributes`, `sync_product_technologies`
  - Replaced local `SyncResult` dataclass with Commerce's Pydantic model via `SyncResultBuilder`
  - Kept slug helpers in `utils.py` (removed SyncResult from it)
- [x] **1.6** TraverseConfig.ready() connector registration — works as-is, no changes needed
- [x] **1.7** Verified: `connector.sync("categories")` dispatches to `sync_categories()` correctly
- [x] **1.8** Verified: `connector.get_sync_operations()` returns all 8 operations
- [x] **1.9** Deleted old `src/connectors/` directory (full parity confirmed in `traverse/connectors/`)

### Phase 2: Document Fetcher Extraction (No Code)
- [x] **2.1** Logged as tech debt in `.agents/backlog.md` with trigger condition (when Router needs file_download tool)
- [x] **2.2** Harvest command cleanup logged as tech debt in `.agents/backlog.md`

### Phase 3: Harvest Command Cleanup (Future)
- [x] **3.1** Logged as tech debt in `.agents/backlog.md`

## 5. Resolved Questions

1. **async_sync() on BaseConnector** — kept on BaseConnector directly. Separate mixin adds complexity without benefit since the fallback (`asyncio.to_thread`) is always available.
2. **Event loop pattern** — HoroshopConnector uses `asyncio.get_event_loop().run_until_complete()` for categories/brands sync methods. Async-first pattern with thread fallback for sync callers is handled by the base class `async_sync()`.
3. **Old `src/connectors/`** — deleted. Full feature parity confirmed in `traverse/connectors/horoshop/`.

**Status**: ✅ Phase 1 Complete | Phase 2-3 deferred (backlog)
