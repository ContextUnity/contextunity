# ContextCore — Full Documentation

**The Kernel of ContextUnity** — shared type system, gRPC contracts, ContextUnit protocol, and security tokens for the entire service mesh.

---

## Overview

ContextCore is the "source of truth" for the entire ecosystem. Every service depends on it for:
- **ContextUnit** — Atomic data exchange format with provenance
- **ContextToken** — Capability-based security tokens
- **gRPC Contracts** — Proto definitions for service boundaries
- **Shared Configuration** — Common settings and validation

### Design Philosophy

1. **Zero Business Logic** — Core is purely infrastructure
2. **Contract Stability** — Proto changes require ecosystem-wide review
3. **Minimal Dependencies** — Lightweight kernel
4. **Type Safety** — Pydantic validation everywhere

---

## Architecture

```
┌────────────────────────────────────────────────────────────────────────────┐
│                              ContextCore                                   │
├────────────────────────────────────────────────────────────────────────────┤
│                                                                            │
│  src/contextcore/                                                          │
│  ├── sdk/                   ← Modular SDK (400-Line Code Scale)            │
│  │   ├── __init__.py        ← Public exports                               │
│  │   ├── context_unit.py    ← ContextUnit, ContextUnitBuilder              │
│  │   ├── models.py          ← Shared Pydantic models                       │
│  │   ├── worker_client.py   ← WorkerClient                                 │
│  │   └── brain/             ← BrainClient subpackage                       │
│  │       ├── base.py        ← Base client class                            │
│  │       ├── knowledge.py   ← Knowledge operations                         │
│  │       ├── commerce.py    ← Commerce operations                          │
│  │       ├── news.py        ← News operations                              │
│  │       ├── memory.py      ← Episodic + entity memory operations          │
│  │       └── traces.py      ← Agent execution trace logging                │
│  │                                                                         │
│  ├── tokens.py              ← ContextToken, TokenBuilder                   │
│  ├── permissions.py         ← Permissions, ToolPolicy, access helpers      │
│  ├── config.py              ← SharedConfig, LogLevel                       │
│  ├── logging.py             ← setup_logging, get_context_unit_logger       │
│  ├── interfaces.py          ← IRead, IWrite base interfaces                │
│  │                                                                         │
│  ├── brain_pb2.py           ← Generated: BrainService                      │
│  ├── commerce_pb2.py        ← Generated: CommerceService                   │
│  ├── worker_pb2.py          ← Generated: WorkerService                     │
│  ├── router_pb2.py          ← Generated: RouterService                     │
│  └── context_unit_pb2.py    ← Generated: ContextUnit proto                 │
│                                                                            │
│  protos/                                                                   │
│  ├── brain.proto            ← Knowledge Store API                          │
│  ├── commerce.proto         ← PIM API                                      │
│  ├── worker.proto           ← Task Runner API                              │
│  ├── router.proto           ← Router API                                   │
│  └── context_unit.proto     ← Base ContextUnit definition                  │
│                                                                            │
└────────────────────────────────────────────────────────────────────────────┘
```

---

## ContextUnit Protocol

The atomic unit of data exchange. Every piece of data flowing through ContextUnity is wrapped in a ContextUnit.

### Structure

```python
from contextcore import ContextUnit, SecurityScopes, UnitMetrics
from uuid import uuid4

unit = ContextUnit(
    unit_id=str(uuid4()),           # Unique identifier
    trace_id=str(uuid4()),          # Request lifecycle tracking
    parent_unit_id=None,            # Parent reference (for DAG)
    modality="text",                # text | audio | spatial
    payload={"query": "..."},       # Actual content
    provenance=["source:web"],      # Data journey trail
    security=SecurityScopes(        # Access control
        read=["knowledge:read"],
        write=["catalog:write"]
    ),
    metrics=UnitMetrics(            # Observability
        latency_ms=0,
        cost_usd=0.0,
        tokens_used=0
    )
)
```

### Key Properties

| Property | Type | Description |
|----------|------|-------------|
| `unit_id` | UUID | Unique identifier for this unit |
| `trace_id` | UUID | Tracks entire request lifecycle |
| `parent_unit_id` | UUID? | Links to parent for DAG traversal |
| `modality` | str | Data type: text, audio, spatial |
| `payload` | dict | The actual data content |
| `provenance` | list[str] | Ordered list of transformations |
| `security` | SecurityScopes | Read/write permissions |
| `metrics` | UnitMetrics | Latency, cost, token tracking |

### Builder Pattern

```python
from contextcore import ContextUnitBuilder

unit = (
    ContextUnitBuilder()
    .with_trace_id("abc-123")
    .with_payload({"content": "Hello"})
    .with_provenance("connector:telegram")
    .with_security(read=["chat:read"])
    .build()
)
```

---

## ContextToken

Capability-based access control tokens.

```python
from contextcore import ContextToken, SecurityScopes

# Create token with permissions
token = ContextToken(
    token_id="token_123",
    permissions=("knowledge:read", "catalog:read"),
    allowed_tenants=("traverse",),  # Empty = admin (all tenants)
    exp_unix=None,                  # No expiration
    revocation_id="rev-XYZ789",     # For instant invalidation
)

# Check authorization
unit = ContextUnit(
    security=SecurityScopes(read=["knowledge:read"])
)

if token.can_read(unit.security):
    print("Access granted!")
```

### Token Fields

| Field | Type | Description |
|-------|------|-------------|
| `token_id` | str | Unique identifier for audit trails |
| `permissions` | tuple[str] | Capability strings (e.g., `"brain:read"`) |
| `allowed_tenants` | tuple[str] | Tenant IDs (empty = admin) |
| `exp_unix` | float? | Expiration timestamp (None = no expiration) |
| `revocation_id` | str? | For instant revocation via RevocationStore |

### Permission Format

Permissions follow the canonical pattern: `{domain}:{action}`

Defined in `contextcore.permissions.Permissions`:

| Constant | Value | Description |
|----------|-------|-------------|
| `BRAIN_READ` | `brain:read` | Read from knowledge store |
| `BRAIN_WRITE` | `brain:write` | Write to knowledge store |
| `MEMORY_READ` | `memory:read` | Read episodic/entity memory |
| `MEMORY_WRITE` | `memory:write` | Write episodic/entity memory |
| `TRACE_READ` | `trace:read` | Read agent traces |
| `TRACE_WRITE` | `trace:write` | Log agent traces |
| `GRAPH_RAG` | `graph:rag` | Access RAG retrieval graph |
| `GRAPH_DISPATCHER` | `graph:dispatcher` | Access dispatcher graph |
| `GRAPH_ALL` | `graph:*` | Access all graphs |
| `TOOL_ALL` | `tool:*` | Access all tools |
| `ADMIN_ALL` | `admin:all` | Superadmin (inherits everything) |

#### Dynamic Builders

```python
from contextcore.permissions import Permissions

Permissions.tool("sql")            # "tool:sql"
Permissions.tool("sql", "read")    # "tool:sql:read"
Permissions.graph("rag_retrieval") # "graph:rag_retrieval"
Permissions.service("brain", "read") # "brain:read"
```

#### Access Checking Helpers

```python
from contextcore.permissions import (
    has_tool_access, has_graph_access,
    extract_tool_names, check_tool_scope,
)

has_tool_access(token.permissions, "brain_search")  # bool
has_graph_access(token.permissions, "rag")          # bool
extract_tool_names(token.permissions)               # frozenset[str]
check_tool_scope(perms, "sql", "write")             # "safe" | "confirm" | "deny"
```

### Advanced Token Security (contextshield)

For production deployments, `contextshield` (private Pro package) provides:
- **DelegationChain** — Cryptographic attenuation trail with signed blocks
- **PolicyEngine** — Declarative authorization rules (time, tenant, context conditions)
- **RevocationStore** — Instant token invalidation via Redis (O(1) lookup)
- **Ed25519 Signing** — Asymmetric signing (private key on Router only)
- **Cloud KMS** — Google Cloud KMS integration for HIPAA/enterprise

See `docs/security_architecture.md` for full architecture.

---


## gRPC Contracts

Proto definitions for service-to-service communication.

### brain.proto

```protobuf
service BrainService {
    rpc Search(SearchRequest) returns (stream SearchResult);
    rpc GraphSearch(GraphSearchRequest) returns (stream GraphSearchResult);
    rpc GetTaxonomy(TaxonomyRequest) returns (TaxonomyResponse);
    rpc IngestDocument(IngestRequest) returns (IngestResult);
    // Memory
    rpc AddEpisode(AddEpisodeRequest) returns (AddEpisodeResponse);
    rpc GetEpisodes(GetEpisodesRequest) returns (GetEpisodesResponse);
    rpc UpsertUserFact(UpsertUserFactRequest) returns (UpsertUserFactResponse);
    rpc GetUserFacts(GetUserFactsRequest) returns (GetUserFactsResponse);
    // Traces
    rpc LogTrace(LogTraceRequest) returns (LogTraceResponse);
    rpc GetTraces(GetTracesRequest) returns (GetTracesResponse);
}
```

### commerce.proto

```protobuf
service CommerceService {
    rpc GetProduct(ProductRequest) returns (ProductResponse);
    rpc UpdateProduct(UpdateRequest) returns (UpdateResponse);
    rpc ListProducts(ListRequest) returns (stream ProductResponse);
}
```

### worker.proto

```protobuf
service WorkerService {
    rpc TriggerWorkflow(WorkflowRequest) returns (WorkflowResponse);
    rpc GetWorkflowStatus(StatusRequest) returns (StatusResponse);
}
```

### Compilation

```bash
./compile_protos.sh
# Generates *_pb2.py and *_pb2_grpc.py files
```

---

## Shared Configuration

Common settings validated with Pydantic.

```python
from contextcore import SharedConfig, LogLevel, load_shared_config_from_env

# Load from environment
config = load_shared_config_from_env()

# Or create explicitly
config = SharedConfig(
    log_level=LogLevel.INFO,
    service_name="my-service",
    service_version="1.0.0",
    redis_url="redis://localhost:6379"
)
```

### Environment Variables

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `LOG_LEVEL` | str | INFO | Logging level |
| `LOG_JSON` | bool | false | Use JSON log format (default: plain text) |
| `SERVICE_NAME` | str | required | Service identifier |
| `SERVICE_VERSION` | str | 0.0.0 | Semantic version |
| `REDIS_URL` | str | - | Redis connection URL |
| `OTEL_ENABLED` | bool | false | OpenTelemetry toggle |
| `OTEL_ENDPOINT` | str | - | OTLP collector URL |

---

## Centralized Logging

Structured logging with automatic secret redaction.
All services MUST use `setup_logging` + `get_context_unit_logger` from ContextCore.

### Log Format

**Plain text** (default, `LOG_JSON=false`):
```
2026-02-14 10:13:58,100 [INFO] contextbrain.service.server: Brain gRPC server starting
2026-02-14 10:13:58,200 [WARNING] contextbrain.service.server: Security: enabled=False, shield=active
```

**JSON** (`LOG_JSON=true`):
```json
{"timestamp": "2026-02-14 10:13:58,100", "level": "INFO", "logger": "contextbrain.service.server", "message": "Brain gRPC server starting"}
```

### Usage

```python
from contextcore import setup_logging, get_context_unit_logger, load_shared_config_from_env

# Setup at application start (reads LOG_LEVEL, LOG_JSON from env)
config = load_shared_config_from_env()
setup_logging(config=config, service_name="myservice")

# Get logger with ContextUnit support (trace_id propagation)
logger = get_context_unit_logger(__name__)

# Log with unit (trace_id auto-included)
logger.info("Processing request", unit=context_unit)

# Safe logging of sensitive data
from contextcore import safe_log_value
logger.info("User data: %s", safe_log_value(user_data))
```

### Secret Redaction

Automatically redacts:
- API keys matching patterns: `sk-*`, `AIza*`
- Passwords in URLs
- Token fields
- Custom patterns via config

---

## Base Interfaces

Abstract interfaces for storage implementations.

```python
from contextcore import IRead, IWrite

class MyStore(IRead, IWrite):
    async def read(self, query: str, token: ContextToken) -> list[ContextUnit]:
        ...
    
    async def write(self, units: list[ContextUnit], token: ContextToken) -> None:
        ...
```

---

## Installation

```bash
# Using uv (recommended)
uv add contextcore

# Using pip
pip install contextcore

# Development
git clone https://github.com/ContextUnity/contextcore.git
cd contextcore && uv sync --dev
```

---

## Development

### Project Structure

```
contextcore/
├── src/contextcore/      # Source code
│   ├── sdk/              # Modular SDK (400-Line Code Scale)
│   │   ├── context_unit.py    # ContextUnit, ContextUnitBuilder
│   │   ├── models.py          # Shared Pydantic models
│   │   ├── worker_client.py   # WorkerClient
│   │   └── brain/             # BrainClient subpackage
│   │       ├── base.py        # Base client class
│   │       ├── knowledge.py   # Knowledge operations
│   │       ├── commerce.py    # Commerce operations
│   │       ├── news.py        # News operations
│   │       ├── memory.py      # Episodic + entity memory
│   │       └── traces.py      # Agent execution traces
│   ├── permissions.py    # Canonical permission registry
│   ├── config.py         # Shared configuration
│   ├── tokens.py         # ContextToken implementation
│   ├── logging.py        # Centralized logging
│   └── interfaces.py     # Base interfaces
├── protos/               # Protocol Buffer definitions
├── tests/                # Test suite
└── docs/                 # Documentation
```

### Running Tests

```bash
# All tests
uv run pytest

# With coverage
uv run pytest --cov=contextcore --cov-report=html

# Specific test
uv run pytest tests/test_sdk.py
```

### Compiling Protos

```bash
# Install tools
uv add grpcio-tools

# Compile
./compile_protos.sh
```

---

## Integration Examples

### Creating a Service

```python
from contextcore import ContextUnit, ContextToken, setup_logging, SharedConfig

# Initialize
config = SharedConfig(service_name="my-service")
setup_logging(config=config)

# Process request
def handle_request(payload: dict, token: ContextToken) -> ContextUnit:
    unit = ContextUnit(
        payload=payload,
        security=SecurityScopes(read=token.permissions)
    )
    unit.provenance.append("service:my-service")
    return unit
```

### gRPC Client

```python
from contextcore import BrainClient

async with BrainClient(host="localhost:50051") as client:
    async for result in client.search("query"):
        print(result)
```

---

## Migrated Service Notes (from retired `services/contextcore/docs/`)

- **Token utilities**: keep extraction/validation helpers centralized to avoid per-service divergence.
- **Usage quality checks**: verify scope coverage, boundary enforcement, and missing/expired token handling.
- **Trace/token propagation**: trace IDs and token context must remain stable across service hops.
- **Serialization guarantees**: token serialization must be deterministic, backward-compatible, and strictly validated.
- **Integration expectations**: enforce token checks at boundaries and propagate token context explicitly downstream.

---

## Links

- **Documentation**: https://contextcore.dev
- **Repository**: https://github.com/ContextUnity/contextcore
- **Proto Reference**: https://contextcore.dev/reference/protos/

---

*Last updated: February 2026*
