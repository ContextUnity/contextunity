# ContextUnity Core — Full Documentation

**The Kernel of ContextUnity** — shared type system, gRPC contracts, ContextUnit protocol, security infrastructure, and service discovery for the entire service mesh.

---

## Overview

contextunity.core is the "source of truth" for the entire ecosystem. Every service depends on it for:
- **ContextUnit** — Atomic data exchange format with provenance
- **ContextToken** — Capability-based security tokens
- **gRPC Contracts** — Proto definitions for all 8 services (via ContextUnit envelope)
- **Security Infrastructure** — Guard, token validation, signing, firewall integration
- **Service Discovery** — Redis-based registration and discovery
- **Shared Configuration** — Common settings and validation
- **Exception Hierarchy** — Unified error codes and gRPC error handling

### Design Philosophy

1. **Zero Business Logic** — Core is purely infrastructure
2. **Contract Stability** — Proto changes require ecosystem-wide review
3. **Minimal Dependencies** — Lightweight kernel
4. **Type Safety** — Pydantic validation everywhere
5. **ContextUnit Envelope** — All gRPC RPCs use `ContextUnit` as the universal message type

---

## Architecture

```
src/contextunity.core/
├── manifest/                ← Declarative Layer (project manifest)
│   ├── models.py            ← ContextUnityProject Pydantic schema
│   ├── generators.py        ← ArtifactGenerator (manifest → service bundles)
│   └── examples/            ← Canonical manifest example + docs
│
├── sdk/                     ← Runtime Layer (clients + bootstrap)
│   ├── __init__.py          ← Public re-exports
│   ├── config.py            ← ProjectBootstrapConfig (validated env config)
│   ├── bootstrap.py         ← bootstrap_standalone(), bootstrap_django()
│   ├── stream.py            ← BiDi ToolExecutorStream transport
│   ├── contextunit.py      ← ContextUnit (Pydantic model)
│   ├── models.py            ← SecurityScopes, UnitMetrics, CotStep, SearchResult
│   ├── router_client.py     ← RouterClient (gRPC)
│   ├── smart_client.py      ← Auto-discovery clients (Brain, Worker)
│   ├── worker_client.py     ← WorkerClient (gRPC)
│   └── brain/               ← BrainClient subpackage
│       ├── base.py          ← BrainClientBase (connection, channel)
│       ├── knowledge.py     ← Search, GraphSearch, Upsert, KG relations
│       ├── commerce.py      ← Commerce operations
│       ├── news.py          ← News engine operations
│       ├── memory.py        ← Episodic + entity memory
│       └── traces.py        ← Agent execution trace logging
│
├── tokens.py                ← ContextToken, TokenBuilder
├── permissions.py           ← Permissions registry, ToolPolicy, access helpers
├── config.py                ← SharedConfig, SharedSecurityConfig, LogLevel
├── logging.py               ← setup_logging, get_contextunit_logger, safe_preview
├── interfaces.py            ← BaseTransformer, Transformer (ABC)
│
├── authz/                   ← Unified Authorization Engine
│   ├── engine.py            ← authorize(), AuthzDecision, VerifiedAuthContext
│   └── __init__.py          ← get_auth_context(), set_auth_context()
│
├── security/                ← Security Infrastructure
│   ├── interceptors.py      ← ServicePermissionInterceptor (base for all services)
│   └── __init__.py          ← check_permission
│
├── permissions/             ← Permission Registry
│   ├── constants.py         ← Permissions class, NAMESPACE_PROFILES
│   ├── inheritance.py       ← PERMISSION_INHERITANCE, expand_permissions
│   └── access.py            ← has_tool_access, has_graph_access, etc.
│
├── brain_pb2.py             ← Generated: BrainService (17 RPCs)
├── commerce_pb2.py          ← Generated: CommerceService (8 RPCs)
├── worker_pb2.py            ← Generated: WorkerService (3 RPCs)
├── router_pb2.py            ← Generated: RouterService
├── admin_pb2.py             ← Generated: AdminService
├── shield_pb2.py            ← Generated: ShieldService
├── zero_pb2.py              ← Generated: ZeroService
└── contextunit_pb2.py      ← Generated: ContextUnit proto

protos/
├── brain.proto              ← Knowledge Store API (17 RPCs)
├── commerce.proto           ← PIM API (8 RPCs)
├── worker.proto             ← Task Runner API (3 RPCs)
├── router.proto             ← Router API
├── admin.proto              ← AdminService API
├── shield.proto             ← ShieldService API
├── zero.proto               ← ZeroService API
└── contextunit.proto       ← Base ContextUnit definition
```

### Package Boundaries

| Package | Role | Runtime deps | Env access |
|---------|------|-------------|------------|
| `manifest/` | Declarative — schema + projection | Only Pydantic | ❌ None |
| `sdk/config` | Config validation | Pydantic | ✅ `os.environ` (single entry point) |
| `sdk/bootstrap` | Entry point | manifest, config, gRPC | ❌ Via config only |
| `sdk/stream` | BiDi transport | gRPC | ❌ None |
| `sdk/clients` | Service clients | gRPC | ❌ Via SharedConfig |

---

## ContextUnit Protocol

The atomic unit of data exchange. Every piece of data flowing through ContextUnity is wrapped in a ContextUnit.

### Structure

```python
from contextunity.core import ContextUnit, SecurityScopes, UnitMetrics
from uuid import uuid4

unit = ContextUnit(
    unit_id=str(uuid4()),           # Unique identifier
    trace_id=str(uuid4()),          # Request lifecycle tracking
    parent_unit_id=None,            # Parent reference (for DAG)
    modality="text",                # text | audio | spatial
    payload={"query": "..."},       # Actual content
    provenance=["source:web"],      # Data journey / delegation chain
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

### gRPC Envelope Pattern

All gRPC services use ContextUnit as the envelope:

```protobuf
// Every RPC uses ContextUnit as input and output
rpc Search(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
rpc Upsert(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
```

The `payload` dict carries operation-specific data. This unifies the protocol across all services.

---

## ContextToken

Capability-based access control tokens.

```python
from contextunity.core import ContextToken, TokenBuilder

# Create token with permissions
token = ContextToken(
    token_id="token_123",
    user_id="user@example.com",     # Identity — SPOT for user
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
| `token_id` | str | Unique identifier for audit provenance |
| `user_id` | str? | User identity — SPOT for all services |
| `permissions` | tuple[str] | Capability strings (e.g., `"brain:read"`) |
| `allowed_tenants` | tuple[str] | Tenant IDs — SPOT for tenant resolution (empty = admin) |
| `exp_unix` | float? | Expiration timestamp (None = no expiration) |
| `revocation_id` | str? | For instant revocation via RevocationStore |

> **Token is SPOT (Single Point of Truth)**: `user_id` and `tenant_id` are
> derived exclusively from the unified `ContextToken` across all ContextUnity services (`commerce`, `router`, `worker`, `view`, `zero`). Request payloads must NOT carry identity
> fields — services extract them from `ContextToken.user_id` and
> `ContextToken.allowed_tenants[0]`.

### Permission Format

Permissions follow the canonical pattern: `{domain}:{action}`

Defined in `contextunity.core.permissions.Permissions`:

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
| `TOOL_ALL` | `tool:*` | Access all tools |
| `ADMIN_ALL` | `admin:all` | Superadmin (inherits everything) |

> **Graph permissions are manifest-driven**: `project-sync` extracts `graph:{template}` from `contextunity.project.yaml` (e.g. `graph:sql_analytics`, `graph:gardener`). Projects receive only their declared graph, never `graph:*`.

#### Dynamic Builders

```python
from contextunity.core.permissions import Permissions

Permissions.tool("sql")            # "tool:sql"
Permissions.tool("sql", "read")    # "tool:sql:read"
Permissions.graph("rag_retrieval") # "graph:rag_retrieval"
Permissions.service("brain", "read") # "brain:read"
```

#### Access Checking Helpers

```python
from contextunity.core.permissions import (
    has_tool_access, has_graph_access,
    extract_tool_names, check_tool_scope,
)

has_tool_access(token.permissions, "brain_search")  # bool
has_graph_access(token.permissions, "rag")          # bool
extract_tool_names(token.permissions)               # frozenset[str]
check_tool_scope(perms, "sql", "write")             # "safe" | "confirm" | "deny"
```

---

## Security Infrastructure

### Unified Authorization Engine (`authz/engine.py`)

All authorization decisions go through a single `authorize()` function:

```python
from contextunity.core.authz import authorize, get_auth_context, VerifiedAuthContext

# In gRPC handler — get verified context from interceptor
auth_ctx = get_auth_context()
decision = authorize(
    auth_ctx,
    permission="brain:write",
    tenant_id="traverse",
    tool_name="sql",
    service="brain",
    rpc_name="Upsert",
)
if decision.denied:
    context.abort(grpc.StatusCode.PERMISSION_DENIED, decision.reason)
```

Checks performed in order:
1. **Token expiry** — fail-closed if expired
2. **Tenant binding** — verify token's `allowed_tenants` covers target tenant
3. **Explicit permission** — check via inheritance-expanded permissions
4. **Tool access** — wildcards (`tool:*`, `admin:all`) resolved
5. **Graph access** — `graph:{template}` from manifest (scoped per-project)
6. **Registration access** — `tools:register` or `tools:register:{project_id}`

### ServicePermissionInterceptor (`security/interceptors.py`)

Base interceptor class used by every gRPC service. Maps RPC methods
to required permissions and creates `VerifiedAuthContext`:

```python
from contextunity.core.security import ServicePermissionInterceptor

class BrainPermissionInterceptor(ServicePermissionInterceptor):
    def __init__(self, *, shield_url: str = ""):
        super().__init__(
            RPC_PERMISSION_MAP,  # {"Search": "brain:read", ...}
            service_name="Brain",
            shield_url=shield_url,
        )
```

Every service has its own interceptor:
- `BrainPermissionInterceptor` — 17 RPCs
- `RouterPermissionInterceptor` — 8 RPCs
- `WorkerPermissionInterceptor` — 3 RPCs
- `ShieldPermissionInterceptor` — 17 RPCs
- `ZeroPermissionInterceptor` — 6 RPCs
- `ViewPermissionInterceptor` — 18 RPCs

All enforced by proto-driven parity tests that auto-fail when a new
RPC is added to `.proto` but missing from `RPC_PERMISSION_MAP`.

### Token Utilities (`token_utils.py`)

Centralized token extraction and forwarding for cross-service calls:

```python
from contextunity.core import (
    extract_token_from_grpc_metadata,
    create_grpc_metadata_with_token,
    extract_token_from_http_request,
    serialize_token,
    parse_token_string,
    TokenMetadataInterceptor,
)

# gRPC: extract token from incoming request
token = extract_token_from_grpc_metadata(context)

# gRPC: forward token to downstream service
metadata = create_grpc_metadata_with_token(token)

# HTTP: extract from Django request
token = extract_token_from_http_request(request)

# Client interceptor: auto-attach token to all outgoing gRPC calls
interceptor = TokenMetadataInterceptor(token)
```

### Signing (`signing.py`)

Defines the `AuthBackend` protocol. Security is always on — auto-detected during bootstrap:

- `SessionTokenBackend` (Enterprise, Shield-signed): Used if `services.shield.enabled` is `true` in manifest and `CU_SHIELD_GRPC_URL` is set.
- `HmacBackend` (Open Source, stdlib only): Used if Shield is disabled but `CU_PROJECT_SECRET` is set.
- `set_signing_backend()` at bootstrap → `get_signing_backend()` everywhere (singleton)
- No `UnsignedBackend`. No `SIGNING_BACKEND` env var. No `SECURITY_ENFORCEMENT`.
- Redis encryption: project secrets stored encrypted via `REDIS_SECRET_KEY`

### Prompt Integrity (`sdk/prompt_integrity.py`)

Content-addressable versioning and HMAC tamper-proofing for LLM prompts.

**Flow:**
1. SDK bootstrap helpers resolve `prompt_ref` → text via `_resolve_prompt_refs()`
2. `_sign_prompt_integrity()` signs each resolved prompt with `HmacBackend(project_id, CU_PROJECT_SECRET)`
3. `prompt_version` (SHA-256[:8]) and `prompt_signature` (serialized `SignedPayload`) are injected into `RouterNode` model fields
4. `ArtifactGenerator` passes them through to the bundle config → Router receives them
5. `SecureNode` verifies the signature at runtime before LLM invocation
6. On mismatch → `TamperDetectedError` (→ `grpc.StatusCode.ABORTED`)
7. `prompt_version` is injected into provenance as `prompt:{llm_name}:{hash}` for contextunity.view observability

```python
from contextunity.core.sdk.prompt_integrity import (
    compute_prompt_version,  # SHA-256[:8] → "a1b2c3d4"
    sign_prompt,             # HMAC sign → "kid.payload.signature"
    verify_prompt,           # Constant-time HMAC verify → bool
)
```

Signing is automatic when `CU_PROJECT_SECRET` is set. No configuration needed.

### Security Utilities (`cli/mint.py`)

contextunity.core provides a built-in CLI for generating Master Keys and project secrets. Because `contextunity.core` is a Python package installed in every service and client project, this CLI is available **anywhere** the SDK is present (in any deployed container or virtual environment):

```bash
# Generate a new CU_PROJECT_SECRET
python -m contextunity.core.cli.mint hmac

# Generate a new SHIELD_MASTER_KEY
python -m contextunity.core.cli.mint shield

# Generate a new REDIS_SECRET_KEY
python -m contextunity.core.cli.mint redis

# Mint a developer token for a specific tenant
CU_PROJECT_SECRET="your-secret-here" \
python -m contextunity.core.cli.mint token \
  --project-id "contextmed" \
  --tenant "contextmed" \
  --permissions "tools:register,tools:execute" \
  --ttl 31536000
```

Produces a `CU_ROUTER_TOKEN` that can be loaded into client environments.

### Administrative Commands (`cli/admin.py`)

`contextunity.core` includes administrative tools for out-of-band operations that require high-privilege infrastructure secrets. The primary use case is securely registering project graphs and capabilities without sending raw secrets over SSH or exposing the Shield SQLite database directly.

#### Project Policy Sync
Allows infrastructure managers to push `contextunity.project.yaml` over a secure gRPC connection to `contextunity.shield` (which persists the definitions into its authoritative database):

```bash
SHIELD_MASTER_KEY="your_vaulted_master_key" \
CU_SHIELD_GRPC_URL="grpc://<shield_ip>:50054" \
uv run python -m contextunity.core.cli.admin sync-policy /path/to/contextunity.project.yaml
```

*Note: This command generates a short-lived "system" token signed by the `SHIELD_MASTER_KEY` and transmits it via `Authorization: Bearer`. contextunity.shield validates the system key and updates the project permissions. This ensures `cu-projects` or CI runners do not need permanent access to Shield's internal database.*

---

## Service Discovery (`discovery.py`)

Redis-based service registration and discovery:

```python
from contextunity.core import register_service, discover_services, ServiceInfo

# Register on startup (auto-heartbeat every TTL/2)
await register_service(
    service="contextunity.brain",
    port=50051,
    tenant_ids=["traverse", "pony"],
    redis_url="redis://localhost:6379",
)

# Discover running instances
instances: list[ServiceInfo] = discover_services(
    service="contextunity.brain",
    redis_url="redis://localhost:6379",
)
```

---

## Exception Hierarchy (`exceptions.py`)

Unified error codes with gRPC status code mapping:

```python
from contextunity.core import (
    ContextUnityError,       # Base for all errors
    ConfigurationError,      # Bad config
    RetrievalError,          # Search/RAG failures
    ProviderError,           # External provider failures
    SecurityError,           # Auth/access failures
    StorageError,            # Database failures
    DatabaseConnectionError, # Connection-level DB failures
    ErrorRegistry,           # Maps error types to gRPC codes
    grpc_error_handler,      # Decorator for gRPC handlers
)
```

All exceptions carry a `code` field for machine-readable error identification.

---

## gRPC Contracts

All proto definitions use `contextunity.core.ContextUnit` as the universal envelope type.

### brain.proto (17 RPCs)

```protobuf
service BrainService {
    // Knowledge
    rpc Search(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
    rpc GraphSearch(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc CreateKGRelation(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc Upsert(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    // Memory
    rpc QueryMemory(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
    rpc AddEpisode(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc GetRecentEpisodes(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
    rpc UpsertFact(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc GetUserFacts(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
    // News
    rpc UpsertNewsItem(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc GetNewsItems(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
    rpc UpsertNewsPost(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc CheckNewsPostExists(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    // Traces
    rpc LogTrace(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc GetTraces(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
    // Taxonomy
    rpc UpsertTaxonomy(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc GetTaxonomy(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
}
```

### commerce.proto (8 RPCs)

```protobuf
service CommerceService {
    rpc GetProduct(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc UpdateProduct(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc GetProducts(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
    rpc UpsertDealerProduct(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc UpdateEnrichment(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc TriggerHarvest(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc GetPendingVerifications(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
    rpc SubmitVerification(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
}
```

### worker.proto (3 RPCs)

```protobuf
service WorkerService {
    rpc StartWorkflow(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc GetTaskStatus(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
    rpc ExecuteCode(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
}
```

### Additional Protos

- **admin.proto** — AdminService for contextunity.view (agent management, traces, memory, health)
- **router.proto** — RouterService (dispatch, invoke graph, plugin management)
- **shield.proto** — ShieldService (firewall check, validate token)
- **zero.proto** — ZeroService (anonymize, deanonymize, session management)

### Compilation

```bash
./compile_protos.sh
# Generates *_pb2.py and *_pb2_grpc.py files for all 8 protos
```

---

## Shared Configuration

Common settings validated with Pydantic.

```python
from contextunity.core import SharedConfig, LogLevel, load_shared_config_from_env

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
| `LOG_JSON` | bool | false | Use JSON log format |
| `SERVICE_NAME` | str | None | Service identifier |
| `SERVICE_VERSION` | str | None | Semantic version |
| `REDIS_URL` | str | None | Redis connection URL |
| `OTEL_ENABLED` | bool | false | OpenTelemetry toggle |
| `OTEL_ENDPOINT` | str | None | OTLP collector URL |
| `TENANT_ID` | str | None | Default tenant identifier |

### Security Configuration

Security is always on — no toggle needed. Backend is auto-detected from environment:

| Variable | Type | Default | Description |
|----------|------|---------|-------------|
| `CU_PROJECT_SECRET` | str | None | HMAC secret (Open Source mode) |
| `CU_SHIELD_GRPC_URL` | str | None | Shield endpoint (Enterprise mode) |
| `REDIS_SECRET_KEY` | str | false | Redis encryption key (false = disabled) |
| `READ_PERMISSION` | str | brain:read | Default read permission |
| `WRITE_PERMISSION` | str | brain:write | Default write permission |

---

## Centralized Logging

Structured logging with automatic secret redaction.

```python
from contextunity.core import setup_logging, get_contextunit_logger, load_shared_config_from_env

# Setup at application start
config = load_shared_config_from_env()
setup_logging(config=config, service_name="myservice")

# Get logger with ContextUnit support (trace_id propagation)
logger = get_contextunit_logger(__name__)

# Log with unit (trace_id auto-included)
logger.info("Processing request", unit=contextunit)

# Safe logging of sensitive data
from contextunity.core import safe_log_value
logger.info("User data: %s", safe_log_value(user_data))
```

---

## Base Interfaces

Abstract interfaces for data transformers.

```python
from contextunity.core.interfaces import BaseTransformer, Transformer

class MyTransformer(Transformer):
    name = "my_transformer"

    async def _transform(self, unit: ContextUnit) -> ContextUnit:
        unit.payload["processed"] = True
        return unit
```

`Transformer` auto-appends its `name` to `unit.provenance` before calling `_transform`.

---

## Installation

```bash
# Using uv (recommended)
uv add contextunity.core

# Development
git clone https://github.com/ContextUnity/contextunity.core.git
cd contextunity.core && uv sync --dev
```

---

## Development

### Running Tests

```bash
uv run pytest
uv run pytest --cov=contextunity.core --cov-report=html
```

### Compiling Protos

```bash
./compile_protos.sh
```

---

## Key Files Reference

| File | Lines | Purpose |
|------|-------|---------|
| `manifest/models.py` | ~400 | ContextUnityProject schema (Pydantic) |
| `manifest/generators.py` | ~180 | ArtifactGenerator — manifest → service bundles |
| `sdk/config.py` | ~220 | ProjectBootstrapConfig — validated env config |
| `sdk/bootstrap.py` | ~460 | `bootstrap_standalone()` / `bootstrap_django()` entry points |
| `sdk/stream.py` | ~320 | BiDi ToolExecutorStream transport |
| `sdk/contextunit.py` | ~200 | ContextUnit Pydantic model |
| `sdk/models.py` | ~60 | SecurityScopes, UnitMetrics, CotStep, SearchResult |
| `sdk/router_client.py` | ~180 | RouterClient (execute_tool, execute_agent) |
| `sdk/smart_client.py` | ~120 | BrainClient, WorkerClient (auto-discovery) |
| `sdk/brain/` | ~600 | BrainClient (modular: knowledge, commerce, news, memory, traces) |
| `sdk/worker_client.py` | ~100 | WorkerClient gRPC wrapper |
| `tokens.py` | ~150 | ContextToken, TokenBuilder |
| `permissions.py` | ~300 | Permission constants, access checkers, ToolPolicy |
| `config.py` | ~330 | SharedConfig, SharedSecurityConfig, LogLevel |
| `logging.py` | ~200 | Structured logging, secret redaction |
| `authz/engine.py` | ~260 | authorize(), AuthzDecision, VerifiedAuthContext |
| `security/interceptors.py` | ~200 | ServicePermissionInterceptor base class |
| `signing.py` | ~200 | SigningBackend protocol, HmacBackend, SessionTokenBackend |
| `token_utils.py` | ~450 | Token extraction/serialization for gRPC and HTTP |
| `discovery.py` | ~260 | Service registration and discovery via Redis |
| `exceptions.py` | ~320 | Error hierarchy, ErrorRegistry, gRPC error handlers |
| `interfaces.py` | ~35 | BaseTransformer, Transformer ABCs |

---

## Links

- **Documentation**: https://contextunity.core.dev
- **Repository**: https://github.com/ContextUnity/contextunity.core

---

*Last updated: March 2026*


---
