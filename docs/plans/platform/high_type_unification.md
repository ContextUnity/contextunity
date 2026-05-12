# Platform Type Unification & Error Contract Validation
**Initiative**: packages/ & services/ (cross-cutting)
**Priority**: High
**Status**: 🔧 In Progress — Phase 0 Complete, Phase 1 Starting

## 1. Context & Goal

We are standardizing type contracts, exception hierarchies, and error handling across the ContextUnity platform. Currently, typing and error handling are highly fragmented. Some services follow a clean, testable pattern (shield, zero); others have accumulated ad-hoc dicts, bare `Exception` raises, and duplicated type definitions (router, brain).

**Rationale & Impact**: Unified contracts make the platform:
- **Predictable**: Every service error maps to a known gRPC status via `ErrorRegistry`.
- **Debuggable**: Structured errors with stable codes propagate cleanly through `@grpc_error_handler`.
- **Maintainable**: Shared `TypedDict`/`TypeAlias` contracts eliminate shape drift between services.
- **Auditable**: Type-checker at 0 errors means no silent `None` returns, no untyped dict leaks.

---

## 2. Analysis: What's Golden (Keep & Extend)

### 2.1 Exception Hierarchy (`core/exceptions.py`) ✅ GOLDEN

The foundation is solid and well-designed:

```
ContextUnityError (code="INTERNAL_ERROR")          ← CORE OWNS
├── ConfigurationError
│   ├── RedisNotAvailable
│   └── ServiceStartupError
├── SecurityError
│   └── TamperDetectedError
├── ProviderError
│   └── StorageError
│       ├── DatabaseConnectionError
│       └── RedisConnectionError
└── PlatformServiceError

ContextrouterError (→ ContextUnityError)             ← ROUTER OWNS
├── RouterGraphBuilderError
├── RouterLLMError
├── RouterModelError
├── RouterRetrievalError
├── RouterToolTimeout
├── RouterStreamError
├── RouterPIIError
├── RouterPluginError
├── RouterRegistryError
└── RouterConnectorError

ContextbrainError (→ ContextUnityError)              ← BRAIN OWNS
├── BrainIngestionError
├── BrainPluginError
├── EmbeddingError
├── BrainStorageError
└── BrainGraphError

CommerceTransformerError (→ ContextUnityError)       ← COMMERCE OWNS
├── HarvestTransformError
└── HarvestAnomalyError

CommerceIngestionError (→ ContextUnityError)         ← COMMERCE OWNS
├── HarvestFetchError
└── HarvestDuplicateError

ModelError (→ ContextUnityError)                     ← ROUTER LEGACY (models/types.py)
├── ModelCapabilityError
├── ModelExhaustedError
├── ModelTimeoutError
├── ModelRateLimitError
└── ModelQuotaExhaustedError
```

**What works well:**
- Every exception has a stable `code` string (`"SECURITY_ERROR"`, `"STORAGE_ERROR"`).
- `ErrorRegistry` provides bidirectional mapping: code → class, class → code.
- `@register_error` decorator for extensibility.
- `ContextUnityError.__init__` accepts `**kwargs` as `details` — structured context without string interpolation.

### 2.2 gRPC Error Decorators (`core/grpc_errors.py`) ✅ GOLDEN

```python
@grpc_error_handler       # Unary RPCs
@grpc_stream_error_handler # Streaming RPCs
```

**What works well:**
- Automatic mapping: `ContextUnityError.code` → `grpc.StatusCode`.
- Trailing metadata with `error-code` for client-side structured handling.
- `asyncio.CancelledError` handled cleanly (not logged as errors).
- `response_factory` hook for custom error response shaping.

### 2.3 Brain Handler Pattern ✅ GOLDEN

`services/brain/service/handlers/knowledge.py` demonstrates the ideal pattern:

```python
class KnowledgeHandlersMixin:
    @grpc_stream_error_handler
    async def Search(self, request, context):
        unit = parse_unit(request)                    # 1. Parse ContextUnit
        token = extract_token_from_context(context)   # 2. Extract auth
        validate_token_for_read(...)                  # 3. Validate permissions
        params = SearchPayload(**unit.payload)         # 4. Validate payload via Pydantic
        validate_tenant_access(token, params.tenant_id, context)  # 5. Tenant check
        # 6. Business logic
        results = await self.storage.hybrid_search(...)
        # 7. Structured response
        for res in results:
            yield make_response(payload={...}, parent_unit=unit)
```

**Pattern**: `decorator → parse → auth → validate → execute → respond`.  
No `try/except Exception` needed — the decorator handles it all.

### 2.4 Brain `payloads.py` ✅ GOLDEN

```python
class StrictPayloadModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

class SearchPayload(StrictPayloadModel):
    tenant_id: str
    query_text: str
    limit: int = 10
    ...
```

**What works well:**
- `extra="forbid"` prevents payload injection attacks.
- Pydantic provides auto-validation, defaults, and typed access.
- Every RPC has its own payload model — no loose `dict[str, Any]` extraction.

### 2.5 Zero `schemas.py` ✅ GOLDEN

```python
class ZeroState(TypedDict):
    session_id: str
    tenant_id: str
    raw_prompt: str
    ...

class ZeroStateUpdate(TypedDict, total=False):
    ...  # same fields, all optional
```

**What works well:**
- Full/Partial state pair (`ZeroState` + `ZeroStateUpdate`) — safe for LangGraph reducers.
- `TypedDict` for shapes that cross the gRPC boundary or state machine boundary.
- `Mapping[str, object]` for read-only parameters (`MiddlewareStats`).
- Dedicated `schemas.py` file per service — single source of truth for shapes.

### 2.6 Router `core/types.py` — StructData & Query ✅ GOLDEN

```python
type StructDataPrimitive = str | int | float | bool | None
type StructDataValue = StructDataPrimitive | list["StructDataValue"] | dict[str, "StructDataValue"]
type StructData = dict[str, StructDataValue]
```

Also `Query = TextQuery | SqlQuery | QueryPayload` discriminated union with `kind` literal.

**What works well:**
- Recursive JSON-safe type eliminates `dict[str, Any]` at serialization boundaries.
- `coerce_struct_data()` utility for boundary normalization.
- Discriminated union pattern for query types.

### 2.7 Core SDK Types (`core/sdk/types.py`) ✅ GOOD, NEEDS EXTENSION

```python
JsonPrimitive: TypeAlias = str | int | float | bool | None
JsonValue: TypeAlias = JsonPrimitive | dict[str, "JsonValue"] | list["JsonValue"]
JsonDict: TypeAlias = dict[str, JsonValue]
ToolPayload: TypeAlias = dict[str, object]
ToolResult: TypeAlias = dict[str, object]
PromptMap: TypeAlias = Mapping[str, object]
```

**Good foundation but too few aliases.** Missing semantic types for commonly repeated shapes.

### 2.8 Service-Level Exception Base Classes ✅ CORRECT PATTERN

```python
# services/router/core/exceptions.py
class ContextrouterError(ContextUnityError): pass

# services/brain/core/exceptions.py
class ContextbrainError(ContextUnityError): pass
```

**What works well:** Thin subclass, inherits `code`/`message`/`details`, caught automatically by gRPC decorators.
**What's missing:** No service-specific sub-exceptions with user-friendly messages.

---

## 3. Analysis: Weaknesses & Issues

### 3.1 Duplicated Types Between Services ❌ CRITICAL

`StructData`, `StructDataValue`, `coerce_struct_data()` are **copy-pasted identically** in:
- `services/router/src/contextunity/router/core/types.py` (PEP 695 `type` syntax)
- `services/brain/src/contextunity/brain/core/types.py` (old `Union` syntax)
- `packages/core/src/contextunity/core/sdk/types.py` (different alias: `JsonValue`)

**All three are the same concept.** Should live in `core` only.

### 3.2 Zero Servicer — Manual gRPC Error Handling ❌ ANTI-PATTERN

```python
# zero/service/servicer.py — EVERY RPC does this:
except Exception as e:
    logger.error("Anonymize failed: %s", e, exc_info=True)
    context.set_code(grpc.StatusCode.INTERNAL)
    context.set_details("Internal processing error")
    return self._build_error("Internal processing error", req_unit)
```

Zero has 0 pyright errors (good typing), but every RPC handler has its own `try/except Exception` block instead of using `@grpc_error_handler`. This is the same boilerplate repeated 7 times. Zero is synchronous (not `async`), so the async decorators don't apply directly — we need sync variants or a wrapper.

### 3.3 Router — Bare `ValueError` / `RuntimeError` Everywhere ❌ CRITICAL

50+ bare exception raises across the router:
- `raise ValueError("entry_point must be a .py file")` — should be `ConfigurationError`
- `raise ValueError(f"Unknown provider: {name}")` — should be `ProviderError`  
- `raise RuntimeError("contextunity.zero anonymization failed")` — should be `PlatformServiceError`
- `ConnectionError` in `stream_executors.py` — should be `PlatformServiceError`

The gRPC decorator's fallback branch catches these and maps them generically (`ValueError → INVALID_ARGUMENT`), but this is a leaky abstraction — the caller doesn't get structured error codes.

### 3.4 Brain — Bare `ValueError` / `RuntimeError` in Ingestion ❌ CRITICAL

Similar to router: 50+ bare exceptions in `ingestion/rag/` subsystem:
- `raise ValueError("BookPlugin._analyze_chunks_batch requires core_cfg")` — should be `ConfigurationError`
- `raise ValueError("No plugin registered for: {source_type}")` — should be `IngestionError`
- `raise RuntimeError(...)` in book plugin — should be `IngestionError` or `GraphBuilderError`

### 3.5 Core `interfaces.py` — Legacy Duplication ❌ REMOVE

`packages/core/src/contextunity/core/interfaces.py` defines `BaseTransformer` and `Transformer` using old `Dict[str, Any]` typing. Meanwhile, `services/router/core/interfaces.py` has a more complete, modern version with `BaseAgent`, `IRead`, `IWrite`, `BaseConnector`, `BaseTransformer`, `BaseProvider`. 

The core version is a ghost — either used by nobody or only by an obsolete path. Should be consolidated.

### 3.6 Router State Duplication ❌ FIX

Two parallel state definitions exist:
1. `router/core/state.py` — Pydantic-based (`_BaseState → InputState → AgentState → OutputState`)
2. `router/cortex/core_state.py` — TypedDict-based (same names, used by LangGraph)

The comment says "During migration..." but both exist and have drifted. Fields are slightly different (`rag_filter`, `grounding_response`, `enable_rag` in cortex version but not in Pydantic version).

### 3.7 Untyped Generic Classes ❌ BULK (403 router + 271 brain errors)

Majority of pyright errors are `reportMissingTypeArgument`:
- `asyncio.Queue` → `asyncio.Queue[dict[str, Any] | None]`
- `asyncio.Future` → `asyncio.Future[dict[str, Any]]`
- Bare `dict`, `list`, `tuple` in function signatures

### 3.8 Brain Mixin Attribute Access ❌ STRUCTURAL

Brain uses mixins (`KnowledgeHandlersMixin`, `TraceHandlersMixin`, etc.) that access `self.storage`, `self.embedder`, `self.duckdb` — but pyright can't see these because the mixin classes don't declare them. Need either:
- A `Protocol` for the mixin host
- Abstract property declarations in a shared base

### 3.9 Router `ModelError` Redefinition ❌ SHADOW

`services/router/src/contextunity/router/modules/models/types.py:257` defines a `ModelError(ContextUnityError)` — but `core/exceptions.py` already has `ModelError`. This shadows the core class and may confuse `ErrorRegistry` lookups.

### 3.10 SDK Clients: The `dict[str, Any]` Black Hole ❌ CRITICAL (MISSED)

Every SDK client method returns `dict[str, Any]`:

```python
# ZeroClient — ALL methods return dict[str, Any]
async def anonymize(...) -> dict[str, Any]
async def scan_pii(...) -> dict[str, Any]

# ShieldClient — 10+ methods, all return dict[str, Any]
async def get_secret(...) -> dict[str, Any]
async def encrypt(...) -> dict[str, Any]

# RouterClient
async def execute_agent(...) -> dict[str, Any]
async def execute_node(...) -> dict[str, Any]

# BrainClient.graph_search
async def graph_search(...) -> dict[str, Any]
```

The **only** exception is `BrainClient.search()` which returns `list[SearchResult]` — the golden example.

This means **the entire type system is defeated at the SDK boundary**. Server-side Pydantic validation is strong, but every caller of the SDK gets `dict[str, Any]` and must guess keys. The type contracts exist on the server but are invisible to the client.

**Fix**: Each SDK method should return a typed `TypedDict` or Pydantic model (like `SearchResult` already does). These response types live in `core/sdk/types.py` or `core/sdk/responses.py` — they are the **client-visible contract**.

### 3.11 Service Helpers: 5x Duplication of `parse_unit` / `make_response` ❌ MISSED

Identical or near-identical helpers are copy-pasted across services:

| Helper | brain | router | shield | worker | zero |
|--------|-------|--------|--------|--------|------|
| `parse_unit()` | ✓ | ✓ | — | ✓ | (inline) |
| `make_response()` | ✓ | ✓ | ✓ | — | `_build_response` |
| `_build_error()` | — | `router_error_response_factory` | — | — | ✓ |
| `extract_token_from_context()` | ✓ | (via interceptor) | — | — | — |
| `validate_tenant_access()` | ✓ | (via interceptor) | — | — | — |

`parse_unit` and `make_response` are literally identical across brain, router, and worker. They should live in `core/sdk/` as reusable service helpers.

The auth helpers (`validate_token_for_read`, `validate_tenant_access`, `resolve_tenant_id`) are Brain-specific but will be needed by any service that does per-RPC auth. Consider promoting to `core/authz/` as a shared service-side auth toolkit.

### 3.12 Multi-Inheritance Exception Pattern Doesn't Scale ❌ SELF-CRITIQUE

The proposed pattern in §4.1 (`BrainIngestionError(ContextbrainError, IngestionError)`) has a **diamond inheritance problem**:

```
ContextUnityError
├── ContextbrainError (code="BRAIN_ERROR")
└── IngestionError    (code="INGESTION_ERROR")
    └── BrainIngestionError(ContextbrainError, IngestionError)
        # Which `code` default wins? MRO says ContextbrainError.
        # But we override anyway, so it's noise, not value.
```

The dual inheritance adds complexity without real benefit. The `isinstance()` check (`isinstance(e, IngestionError)`) seems useful but nobody actually does that — the gRPC decorator checks `e.code`, not `isinstance`. The `ErrorRegistry` also maps by code string.

**Better pattern**: Single inheritance from service base, use `code` string prefix for categorization:

```python
class BrainIngestionError(ContextbrainError):
    code = "BRAIN_INGESTION_FAILED"
    message = "Document ingestion failed"
```

The code prefix `BRAIN_` is sufficient for filtering. No diamond, no MRO surprises.

---

## 4. Architecture Recommendations

### 4.1 Service Exception Registry Pattern (REVISED)

Single inheritance from service base. No diamond patterns. Each exception carries:
- `code` — stable string for `ErrorRegistry` + gRPC trailing metadata
- `message` — **safe default** that goes to the client (never leaks internals)
- Constructor `message` param can override the default when extra context is safe
- `details` kwargs — server-side debug context, logged but **never** sent to client

```python
# services/brain/core/exceptions.py
from contextunity.core.exceptions import ContextUnityError, register_error

class ContextbrainError(ContextUnityError):
    """Base exception for contextunity.brain."""
    code = "BRAIN_ERROR"
    message = "Brain service error"

@register_error("BRAIN_EMBEDDING_FAILED")
class EmbeddingError(ContextbrainError):
    code = "BRAIN_EMBEDDING_FAILED"
    message = "Failed to generate embeddings"

@register_error("BRAIN_INGESTION_FAILED")
class BrainIngestionError(ContextbrainError):
    code = "BRAIN_INGESTION_FAILED"
    message = "Document ingestion failed"

@register_error("BRAIN_STORAGE_UNAVAILABLE")
class BrainStorageError(ContextbrainError):
    code = "BRAIN_STORAGE_UNAVAILABLE"
    message = "Brain storage is unavailable"

@register_error("BRAIN_PLUGIN_ERROR")
class BrainPluginError(ContextbrainError):
    code = "BRAIN_PLUGIN_ERROR"
    message = "Ingestion plugin failed"
```

**Usage in service code:**
```python
# Safe — client sees default message "Document ingestion failed"
raise BrainIngestionError(source_type="video", file_path=path)

# Safe — client sees custom message, debug info in details
raise BrainIngestionError(
    message="Document ingestion failed: unsupported format 'xyz'",
    source_type=source_type, chunk_count=len(chunks),
)
```

**Pattern rules:**
1. Service base inherits `ContextUnityError` (single inheritance, no diamonds).
2. Every sub-exception has a stable `code` string with service prefix (`BRAIN_`, `ROUTER_`).
3. Default `message` is safe for client exposure.
4. `@register_error` auto-registers with `ErrorRegistry`.
5. `details` kwargs are debug-only — logged server-side, never in gRPC response.

### 4.2 Move StructData to Core

**Action:** Consolidate `StructData`/`StructDataValue`/`coerce_struct_data` into `core/sdk/types.py`. Router and Brain import from there. Delete the local copies.

### 4.3 Remove Core `interfaces.py`

**Action:** Delete `packages/core/src/contextunity/core/interfaces.py`. If anything imports `BaseTransformer` from core, redirect to `contextunity.router.core.interfaces`.

### 4.4 Missing High-Level Contracts for Inter-Service Typing

**What NOT to do**: Bare `TypeAlias` aliases like `TenantId = str` don't enforce anything — pyright treats them as transparent, so `TenantId` and `str` are interchangeable. This adds noise without value.

**What actually helps**: Typed response contracts for SDK clients and shared payload shapes.

#### 4.4a SDK Response Types (NEW — `core/sdk/responses.py`)

Replace every `-> dict[str, Any]` in SDK clients with typed returns:

```python
# core/sdk/responses.py
class AnonymizeResult(TypedDict):
    anonymized_text: str
    entities_masked: int
    entity_types: list[str]
    session_id: str

class GraphSearchResult(TypedDict):
    nodes: list[dict[str, StructDataValue]]
    edges: list[dict[str, StructDataValue]]

class SecretResult(TypedDict, total=False):
    value: str
    version: int
    tenant_id: str
```

The pattern: **one response TypedDict per SDK method** (or per logical group). Same approach as `SearchResult` which already exists and works well.

#### 4.4b Shared Service Helpers (NEW — `core/sdk/service_helpers.py`)

Deduplicate `parse_unit()` and `make_response()` into core:

```python
# core/sdk/service_helpers.py
def parse_unit(request: Any) -> ContextUnit: ...
def make_response(payload: dict[str, Any], parent_unit: ContextUnit | None = None) -> Any: ...
```

#### 4.4c StructData consolidation

`StructData`/`StructDataValue`/`coerce_struct_data` must live in `core/sdk/types.py` only. Delete copies from router and brain.

#### 4.4d GrpcMetadata type

```python
GrpcMetadata: TypeAlias = list[tuple[str, str]]
```

Used by every SDK client's `_get_metadata()` — currently untyped everywhere.

### 4.5 Zero Error Handling: Sync-Aware Pattern

Zero's synchronous servicer can't use async `@grpc_error_handler`. Options:
1. **Add `@grpc_sync_error_handler`** to `core/grpc_errors.py` — same logic, no `async`/`await`.
2. **Migrate Zero to async** (bigger effort, better long-term).

Recommendation: Option 1 first (minimal disruption), migrate to async later.

### 4.6 Brain Mixin Protocol

```python
# services/brain/core/contracts.py — NEW
from typing import Protocol, runtime_checkable

@runtime_checkable
class BrainServiceHost(Protocol):
    """Protocol for Brain mixin host — declares shared attributes."""
    storage: KnowledgeStoreProtocol
    duckdb: DuckDBStore
    embedder: BaseEmbedder
```

All handler mixins can then declare `self: BrainServiceHost` in their method signatures, or inherit from a common abstract base.

### 4.7 Core Diet — Move Domain Exceptions Back to Services

Core currently has 15+ exception classes. Many are **domain-specific** and violate the principle that core defines infrastructure, not business logic. Audit:

| Exception | Currently | Used By | Recommendation |
|-----------|-----------|---------|----------------|
| `ConfigurationError` | core | everywhere | **keep** — infrastructure |
| `SecurityError` | core | everywhere | **keep** — infrastructure |
| `TamperDetectedError` | core | shield | **keep** — inherits SecurityError |
| `ProviderError` | core | abstract | **keep** — base for StorageError |
| `StorageError` | core | brain, worker | **keep** — infrastructure |
| `DatabaseConnectionError` | core | brain | **keep** — inherits StorageError |
| `RedisConnectionError` | core | discovery | **keep** — infrastructure |
| `PlatformServiceError` | core | SDK clients | **keep** — cross-service calls |
| `ServiceStartupError` | core | CLI | **keep** — infrastructure |
| `RedisNotAvailable` | core | discovery | **keep** — infrastructure |
| `IntentDetectionError` | core | **nobody uses it** | **delete** — unused |
| `RetrievalError` | core | router (1 site) | **move → router** |
| `ConnectorError` | core | workshop (1 site) | **move → workshop** |
| `ModelError` | core | router (shadowed!) | **move → router** (already there as a hierarchy) |
| `IngestionError` | core | brain (1 site) | **move → brain** as `BrainIngestionError` |
| `GraphBuilderError` | core | router (20+ sites), brain (1) | **move → router** |
| `TransformerError` | core | **nobody uses it** | **delete** — unused |
| `LLMExecutionError` | core | router (4 sites) | **move → router** |
| `FederatedToolTimeout` | core | router (2 sites) | **move → router** |

**After diet, core keeps only:**
```
ContextUnityError
├── ConfigurationError
│   ├── RedisNotAvailable
│   └── ServiceStartupError
├── SecurityError
│   └── TamperDetectedError
├── ProviderError
│   └── StorageError
│       ├── DatabaseConnectionError
│       └── RedisConnectionError
└── PlatformServiceError
```

10 classes (from 18). Pure infrastructure. No domain logic.

The gRPC decorator and `ErrorRegistry` don't need the classes in core — they work via `code` string and `ContextUnityError` base class.

### 4.8 Per-Service Exception Registries — Full Design

Each service gets its own `exceptions.py` with a complete sub-hierarchy. The `code` prefix determines gRPC status mapping:

```python
# core/grpc_errors.py — extended prefix-based mapping
def get_grpc_status_code(error: ContextUnityError) -> grpc.StatusCode:
    # 1. Exact code match (existing)
    exact = _CODE_TO_STATUS.get(error.code)
    if exact:
        return exact
    # 2. Prefix match (NEW) — BRAIN_*, ROUTER_*
    prefix = error.code.split("_")[0]
    return _PREFIX_TO_STATUS.get(prefix, grpc.StatusCode.INTERNAL)
```

**Router `exceptions.py`** (absorbs from core):
```python
class ContextrouterError(ContextUnityError):
    code = "ROUTER_ERROR"
    message = "Router service error"

# Moved from core:
class RouterRetrievalError(ContextrouterError):   # was RetrievalError
    code = "ROUTER_RETRIEVAL_ERROR"
    message = "Knowledge retrieval failed"

class RouterGraphBuilderError(ContextrouterError):  # was GraphBuilderError
    code = "ROUTER_GRAPH_BUILDER_ERROR"
    message = "Graph compilation failed"

class RouterLLMError(ContextrouterError):  # was LLMExecutionError
    code = "ROUTER_LLM_ERROR"
    message = "LLM invocation failed"

class RouterPIIError(ContextrouterError):  # was RuntimeError in pii.py
    code = "ROUTER_PII_ERROR"
    message = "Privacy service unavailable"

class RouterStreamError(ContextrouterError):
    code = "ROUTER_STREAM_ERROR"
    message = "Stream execution failed"

class RouterToolTimeout(ContextrouterError):  # was FederatedToolTimeout
    code = "ROUTER_TOOL_TIMEOUT"
    message = "Federated tool execution timed out"

# Router's ModelError sub-hierarchy (already exists, just needs code strings):
class RouterModelError(ContextrouterError):
    code = "ROUTER_MODEL_ERROR"
    message = "Model invocation failed"

class ModelCapabilityError(RouterModelError):
    code = "ROUTER_MODEL_CAPABILITY"
    message = "Model does not support required modalities"

class ModelExhaustedError(RouterModelError):
    code = "ROUTER_MODEL_EXHAUSTED"
    message = "All candidate models failed"

class ModelRateLimitError(RouterModelError):
    code = "ROUTER_MODEL_RATE_LIMIT"
    message = "Model rate limited, retry later"
```

This is a **good idea** because:
1. Each service owns its exception definitions — no coupling to core for domain errors.
2. Messages are user-friendly by default — safe to send to gRPC clients.
3. `code` prefix (`ROUTER_`, `BRAIN_`) enables service identification from error codes alone.
4. `ErrorRegistry` auto-discovers via `@register_error` at import time.
5. Core stays thin — only infrastructure exceptions.

### 4.9 Universal RPC Handler — Eliminate Boilerplate

Every Brain handler has identical boilerplate:
```python
@grpc_error_handler
async def Search(self, request, context):
    unit = parse_unit(request)                      # ← identical
    token = extract_token_from_context(context)      # ← identical
    validate_token_for_read(unit, token, context, ...) # ← identical
    params = SearchPayload(**unit.payload)            # ← only payload type varies
    validate_tenant_access(token, params.tenant_id, context)  # ← identical
    validate_user_access(token, params.user_id, context)      # ← identical
    # ... actual logic
```

**Proposed: `@rpc_handler` decorator** (lives in `core/sdk/service_helpers.py`):

```python
from contextunity.core.sdk.service_helpers import rpc_handler

class KnowledgeHandlersMixin:
    @rpc_handler(
        payload_type=SearchPayload,
        permission="brain:read",
        stream=True,
    )
    async def Search(self, params: SearchPayload, token: ContextToken, unit: ContextUnit, context):
        # Pure business logic — no boilerplate
        query_vec = await self.embedder.embed_async(params.query_text)
        results = await self.storage.hybrid_search(
            query_text=params.query_text,
            query_vec=query_vec,
            tenant_id=params.tenant_id,
        )
        for res in results:
            yield make_response(payload={...}, parent_unit=unit)
```

The decorator handles: parse → auth → validate payload → validate tenant → validate user → call handler → error handling. The handler receives only typed, validated data.

**This is additive** — existing handlers keep working, new handlers adopt gradually.

---

## 5. Pyright Error Summary (Baseline)

| Component | Errors | Primary Categories |
|-----------|--------|--------------------|
| `packages/core` | **0** | — |
| `packages/cli` | **13** | Missing generic args (`dict`, `dict`) |
| `services/router` | **403** | Missing generic args, `Future`, `Queue`, bare `dict`/`list` |
| `services/brain` | **271** | Missing generic args, mixin attribute access, `Any` usage |
| `services/zero` | **0** | — |
| `services/shield` | **0** | — |
| **TOTAL** | **687** | |

---

## 6. Execution Steps (Embedded ToDo)

### Phase 0: Core Diet + Contracts Consolidation
- [ ] **Core exception diet**: Delete `IntentDetectionError`, `TransformerError` (unused). Move `RetrievalError`, `GraphBuilderError`, `LLMExecutionError`, `FederatedToolTimeout`, `ConnectorError`, `ModelError`, `IngestionError` to their respective services.
- [ ] **Update gRPC status mapping** in `core/grpc_errors.py` — add prefix-based fallback so service codes (`ROUTER_*`, `BRAIN_*`) map correctly without hardcoding every code in core.
- [ ] **Create `BaseSDKClient`** in `core/sdk/clients/base.py` — consolidate `__init__` (proto loading, discovery, channel, stub), `_get_metadata()`, `_grpc_unary()`, `_grpc_stream()`, `close()`, `__aenter__`/`__aexit__`. All 5 clients inherit. Absorbs 5x `_ensure_protos()` duplication. Fixes missing gRPC error mapping in Zero/Shield/RouterAsync/Worker clients.
- [ ] **Consolidate `interfaces.py`** — brain and router have identical copies (6 ABCs: `BaseAgent`, `IRead`, `IWrite`, `BaseConnector`, `BaseTransformer`, `BaseProvider`). Merge into `core/sdk/interfaces.py`. Delete both service-local copies.
- [ ] **Move `StructData` + `StrictPayloadModel` to `core/sdk/types.py`** — unify the three `StructData` copies and two `StrictPayloadModel` copies. `StrictPayloadModel` is a contract class (all 28+ payloads inherit from it).
- [ ] **Create `core/sdk/responses.py`** — typed response `TypedDict`s for all SDK client methods.
- [ ] **Create `core/sdk/service_helpers.py`** — deduplicate `parse_unit()`, `make_response()`, `rpc_handler()` decorator.
- [ ] **Add `GrpcMetadata` type alias** to `core/sdk/types.py`.
- [ ] **Audit `core/interfaces.py`** — verify no live imports, then delete if unused.
- [ ] **Add `@grpc_sync_error_handler`** to `core/grpc_errors.py` for Zero.
- [ ] **Re-run pyright on `packages/core`** — must remain at 0 errors.

### Phase 1: Service Exception Registries (single inheritance, no diamonds)
- [ ] **Router `exceptions.py`** — expand `ContextrouterError` with single-inheritance subclasses:
  - `RouterPluginError(ContextrouterError)` code=`ROUTER_PLUGIN_ERROR`
  - `RouterRegistryError(ContextrouterError)` code=`ROUTER_REGISTRY_ERROR`
  - `RouterStreamError(ContextrouterError)` code=`ROUTER_STREAM_ERROR`
  - `RouterLLMError(ContextrouterError)` code=`ROUTER_LLM_ERROR`
  - `RouterPIIError(ContextrouterError)` code=`ROUTER_PII_ERROR` (replaces `RuntimeError` in `cortex/utils/pii.py`)
- [ ] **Brain `exceptions.py`** — expand `ContextbrainError` with:
  - `EmbeddingError(ContextbrainError)` code=`BRAIN_EMBEDDING_FAILED`
  - `BrainIngestionError(ContextbrainError)` code=`BRAIN_INGESTION_FAILED`
  - `BrainStorageError(ContextbrainError)` code=`BRAIN_STORAGE_UNAVAILABLE`
  - `BrainPluginError(ContextbrainError)` code=`BRAIN_PLUGIN_ERROR`
- [ ] **Replace all bare `ValueError`/`RuntimeError`** in router (87 sites) and brain (43 sites) with service-specific exceptions.
- [ ] **Remove duplicate `ModelError`** from `router/modules/models/types.py` — use `core.exceptions.ModelError`.
- [ ] **Shield `exceptions.py`** — create `ContextshieldError` with subclasses for Shield's 17 bare `ValueError` raises.
- [ ] **Register all new exception codes** via `@register_error` decorator.

### Phase 1b: SDK Client Return Types
- [ ] **Update `ZeroClient`** — all 6 methods return typed `TypedDict` instead of `dict[str, Any]`.
- [ ] **Update `ShieldClient`** — all 10 methods return typed responses.
- [ ] **Update `RouterClient`** — `execute_agent`, `execute_node`, `stream_agent` return typed responses.
- [ ] **Update `BrainClient`** — `graph_search` returns `GraphSearchResult`, `upsert` returns `UpsertResult`, etc.
- [ ] **Migrate `_call()` pattern** in ZeroClient/ShieldClient to parse response into typed model.

### Phase 2: Router Type Hardening (403 → 0 errors)
- [ ] **Fix `stream_executors.py`** — add generic args: `asyncio.Queue[dict[str, Any] | None]`, `asyncio.Future[dict[str, Any]]`, typed `PendingRequest`.
- [ ] **Delete `ContextUnit = Any` else-branch** in `router/core/interfaces.py` — `from __future__ import annotations` already makes this unnecessary. Remove all 3 `# type: ignore` lines.
- [ ] **Resolve state duplication** — merge `core/state.py` and `cortex/core_state.py` into one canonical definition.
- [ ] **Sweep all `dict`/`list`/`tuple`** without type args in router. Apply `dict[str, Any]`, `list[str]`, etc.
- [ ] **Re-run pyright on `services/router`** — target 0 errors.

### Phase 3: Brain Type Hardening (271 → 0 errors)
- [ ] **Define `BrainServiceHost` Protocol** — declare `storage`, `duckdb`, `embedder` for mixin resolution.
- [ ] **Fix mixin attribute access errors** — all handler mixins reference the protocol.
- [ ] **Delete `ContextUnit = Any` else-branch** in `brain/core/interfaces.py` — same fix as router.
- [ ] **Tighten `KnowledgeStoreProtocol`** — replace `Any` in `upsert_graph(nodes: list[Any])` with domain models.
- [ ] **Replace local StructData** with `core` import.
- [ ] **Sweep all `dict`/`list`** without type args in brain.
- [ ] **Re-run pyright on `services/brain`** — target 0 errors.

### Phase 4: Zero & CLI Cleanup
- [ ] **Apply `@grpc_sync_error_handler`** to all Zero servicer RPCs — remove 7 manual `try/except Exception` blocks.
- [ ] **Fix CLI 13 errors** — add missing generic args in `tui.py` and `tui_projects.py`.
- [ ] **Re-run pyright on `services/zero`** and `packages/cli` — must remain at 0 errors.

### Phase 5: Verification & Audit
- [ ] **Run `uv run ruff check packages/ services/`** — clean.
- [ ] **Run `uv run ruff format --check packages/ services/`** — clean.
- [ ] **Run `.venv/bin/basedpyright --level error` across all 6 targets** — 0 errors globally.
- [ ] **Audit**: No bare `Exception`, `ValueError`, `RuntimeError`, `PermissionError` raised for platform failures (grep scan).
- [ ] **Audit**: No new `type: ignore` or `pyright: ignore` without inline justification.
- [ ] **Audit**: All exception `code` strings registered in `ErrorRegistry`.
- [ ] **Audit `except Exception` in handlers**: every `except Exception` in `service/handlers/`, `service/servicer.py`, `cortex/compiler/` must re-raise as domain exception or have `# graceful-degrade: <reason>` comment.
- [ ] **Update tests**: `test_exceptions_contract.py` in router, brain, and shield to validate new exception classes.

---

## 7. Boundaries & Invariants

- `ContextUnit` envelope **must remain** the single inter-service payload contract.
- **Core = infrastructure only**. Domain exceptions, domain types, business logic — all in services.
- Core exceptions: `ContextUnityError`, `ConfigurationError`, `SecurityError`, `StorageError`, `PlatformServiceError` (and their direct subclasses).
- Service exceptions: everything domain-specific (`ROUTER_*`, `BRAIN_*`, `SHIELD_*`).
- New `TypedDict`/`TypeAlias` contracts live in explicit boundary modules (`types.py`, `contracts.py`, `schemas.py`).
- SDK client methods **must** return typed responses, not `dict[str, Any]`.
- SDK clients **must** inherit `BaseSDKClient` for consistent error mapping and metadata handling.
- Service helpers (`parse_unit`, `make_response`) **must** be imported from core, not copy-pasted.
- Shared ABCs (`BaseAgent`, `BaseConnector`, etc.) live in `core/sdk/interfaces.py` — not duplicated per service.
- No `ContextUnit = Any` runtime hacks. Use `from __future__ import annotations` + `TYPE_CHECKING`.
- No `Any` without inline comment justifying why stronger typing is not feasible.
- No `type: ignore` without inline justification.
- All exceptions crossing gRPC boundary **must** inherit from `ContextUnityError`.
- `ErrorRegistry` **must** contain all error codes used in production.
- Exception `message` defaults **must** be safe for client exposure.
