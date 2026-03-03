---
trigger: always_on
---

# ContextCore Rules (The Kernel)

## Role
ContextCore is the "source of truth" for the entire ecosystem. It defines the Shared Language (types, interfaces, protocols) ensuring all `context*` services remain synchronized and interoperable.

## 🔴 CRITICAL: ContextUnit Protocol (MANDATORY)

**ALL gRPC communication MUST use ContextUnit as the ONLY data contract.**

### The Rule
```
❌ FORBIDDEN: Domain-specific proto messages (SearchRequest, NewsItem, etc.)
✅ REQUIRED:  ContextUnit with domain data in payload field
```

### Enforcement
1. **Proto files** — All RPC methods accept `(ContextUnit) returns (ContextUnit)`
2. **Server-side** — Validate `payload` using Pydantic models (`payloads.py`)
3. **Client-side** — Use SDK (`BrainClient`) or build ContextUnit manually

### SDK First (Recommended)
```python
# ✅ CORRECT: Use SDK for common operations
from contextcore import BrainClient

client = BrainClient(host="localhost:50051")
results = await client.search(tenant_id="abc", query_text="test")
await client.upsert_news_item(tenant_id="abc", url="...", headline="...")
```

### Direct gRPC (Only when SDK doesn't support)
```python
# ⚠️ ONLY if SDK lacks the method - then add it to SDK!
from contextcore import ContextUnit, brain_pb2_grpc, context_unit_pb2

unit = ContextUnit(
    payload={"tenant_id": "abc", "custom_field": "value"},
    provenance=["my_service:operation"],
)
response_pb = await stub.CustomMethod(unit.to_protobuf(context_unit_pb2))
```

### Adding New gRPC Methods
1. Add RPC to `.proto` with `(ContextUnit) returns (ContextUnit)`
2. Create Pydantic payload model in `payloads.py`
3. Implement handler in service using Pydantic validation
4. **Add SDK method** to `contextcore/sdk.py`
5. Update callers to use SDK

## Core Component: ContextUnit Structure
- `unit_id`: UUIDv4 unique identifier
- `trace_id`: UUIDv4 for request lifecycle tracking
- `parent_unit_id`: Parent reference
- `modality`: `text`, `audio`, or `spatial`
- `payload`: **Domain-specific data goes here** (dict → Pydantic on server)
- `provenance`: Trace of the data's journey (format: `service:component:action`)
- `metrics`: Latency (ms), cost (usd), and token usage
- `security`: Capability-based restrictions (read/write scopes)

## Provenance Format
```
sdk:brain_client:search       # SDK call
router:news_engine:harvest    # Router graph step
brain:search                  # Brain service operation
worker:gardener               # Worker workflow
```

**Rule**: If a step isn't in `provenance`, it didn't happen.

## Tracing & Observability
- **Observability First**: Traces derived from `ContextUnit.provenance` and `chain_of_thought`
- **Trace Propagation**: Propagate `trace_id` across all service boundaries
- **Telemetry**: OpenTelemetry (OTEL) compatible formats

## Authorization: ContextUnit Protocol (NOT Biscuit)
- `token_id`: Unique identifier for audit trails
- `permissions`: Capability strings (e.g., "catalog:read", "dispatcher:execute")
- `allowed_tenants`: Tenant isolation — empty = admin (all tenants)
- `exp_unix`: Expiration timestamp
- **Attenuation**: `TokenBuilder.attenuate()` reduces permissions (no escalation)

ContextToken validates against `ContextUnit.security` (SecurityScopes) for access.

### SigningBackend (contextcore.signing)
- `HmacBackend`: Phase 0 (dev/staging, symmetric shared secret)
- `Ed25519Backend`: Phase 1 (production, asymmetric: Router signs, others verify-only)
- `KmsBackend`: Phase 2 (enterprise, Cloud KMS/HSM, kid-based rotation)

### Token handling rules
- ALWAYS use `contextcore.token_utils` (`serialize_token`, `parse_token_string`)
- NEVER write inline HMAC/crypto code in services
- ALWAYS pass `backend=` or `secret_key=` explicitly, avoid env fallbacks

## Centralized Exception Hierarchy (`contextcore.exceptions`)

All services MUST use the unified exception hierarchy from `contextcore.exceptions`.

### Base Class
```python
from contextcore.exceptions import ContextUnityError  # Base for ALL service errors
```

### Hierarchy
```
ContextUnityError           ← base for everything
├── ConfigurationError      ← CONFIGURATION_ERROR
├── SecurityError           ← SECURITY_ERROR
│   ├── ShieldBlockedError  ← (contextshield)
│   └── PIILeakageError     ← (contextzero)
├── ProviderError           ← PROVIDER_ERROR
│   └── StorageError        ← STORAGE_ERROR
│       └── DatabaseConnectionError
├── RetrievalError          ← RETRIEVAL_ERROR
├── ModelError              ← MODEL_ERROR
├── IngestionError          ← INGESTION_ERROR
├── ConnectorError          ← CONNECTOR_ERROR
├── TransformerError        ← TRANSFORMER_ERROR
├── GraphBuilderError       ← GRAPH_BUILDER_ERROR
└── IntentDetectionError    ← INTENT_ERROR
```

### Service-specific subclasses
Services define ONLY their base class — no re-exports of shared exceptions:
```python
# contextbrain/core/exceptions.py — ENTIRE file:
from contextcore.exceptions import ContextUnityError
class ContextbrainError(ContextUnityError): pass

# All other exceptions import from contextcore directly:
from contextcore.exceptions import StorageError, grpc_error_handler
```

### gRPC Error Handlers (from contextcore)
```python
from contextcore.exceptions import grpc_error_handler, grpc_stream_error_handler

@grpc_error_handler        # For unary RPCs
async def MyMethod(self, request, context): ...

@grpc_stream_error_handler  # For streaming RPCs
async def MyStream(self, request, context): yield ...
```

### 🚫 FORBIDDEN
- Defining exceptions that inherit from bare `Exception` — ALWAYS use `ContextUnityError`
- Copy-pasting ErrorRegistry or gRPC handlers — import from `contextcore.exceptions`
- Re-exporting shared exceptions from service modules — ONE import path only (`contextcore.exceptions`)
- Defining `get_grpc_status_code()` locally — it lives in `contextcore.exceptions`

## Technical Standards
1. **Pydantic Validation**: All payload validation via Pydantic models
2. **SDK Wrapper**: All common operations exposed via `BrainClient`/`WorkerClient`
3. **gRPC Contracts**: `.proto` files define service boundaries (ContextUnit only)
4. **SharedConfig + SharedSecurityConfig**: Pydantic settings for cross-service configuration
5. **SigningBackend**: Token signing/verification in `contextcore.signing`
6. **Exception Hierarchy**: All errors inherit from `ContextUnityError` in `contextcore.exceptions`

## 🚫 Configuration Rules (STRICT)
1. **No direct `os.getenv()`** for managed settings — use config objects
2. **No standalone `SecurityConfig`** — extend `SharedSecurityConfig`
3. **No inline HMAC** — use `SigningBackend` via `contextcore.signing`
4. **No local proto imports** — import from `contextcore`
5. **All public modules must have `__all__`** — explicit exports only
6. **Architecture conformance**: `tests/test_architecture_conformance.py` enforces all rules

## 🚫 7. Configuration Enums (use_enum_values=True)
Because `SharedConfig` uses `use_enum_values = True`, accessing Enum-typed fields (like `log_level`) will **always return a raw `str`**, not an Enum instance.
```python
# ❌ FORBIDDEN: Will raise AttributeError ("str has no attribute value")
self.log_level = shared_config.log_level.value

# ❌ FORBIDDEN: "Magic" workarounds
self.log_level = getattr(shared_config.log_level, "value", str(shared_config.log_level))

# ✅ REQUIRED: Direct assignment (Pydantic already returned the raw string)
self.log_level = shared_config.log_level
```

## 🚫 8. Native LLM SDKs (MANDATORY)
**Never use `langchain-openai` (or similar heavy wrappers) inside LLM provider implementations.**
Service providers (`inception.py`, `openai.py`, `local_openai.py`, etc.) MUST use the native `openai` / `langfuse.openai` SDK directly to avoid dependency conflicts, simplify Pydantic V2 upgrades, and maintain zero-overhead HTTP communication.
- ALWAYS use `_openai_compat.build_native_openai_messages(request)` to parse `ContextUnit` into list of dicts.
- ALWAYS rely on `AsyncOpenAI(api_key=..., base_url=...)` natively.

## Development Constraints
- **Zero Business Logic**: Core contains only types, interfaces, and primitives
- **SDK First**: Common operations go into SDK, not direct gRPC
- **Protocol Consistency**: Any change triggers review of all dependent services
- **No Domain Protos**: Never create domain-specific Request/Response messages
