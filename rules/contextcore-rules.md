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

## Authorization: ContextToken
- `token_id`: Unique identifier for audit trails
- `permissions`: Capability strings (e.g., "catalog:read", "product:write")
- `exp_unix`: Expiration timestamp

ContextToken validates against `ContextUnit.security` for access control.

## Technical Standards
1. **Pydantic Validation**: All payload validation via Pydantic models
2. **SDK Wrapper**: All common operations exposed via `BrainClient`/`WorkerClient`
3. **gRPC Contracts**: `.proto` files define service boundaries (ContextUnit only)
4. **Shared Config**: Pydantic settings for cross-service configuration

## Development Constraints
- **Zero Business Logic**: Core contains only types, interfaces, and primitives
- **SDK First**: Common operations go into SDK, not direct gRPC
- **Protocol Consistency**: Any change triggers review of all dependent services
- **No Domain Protos**: Never create domain-specific Request/Response messages
