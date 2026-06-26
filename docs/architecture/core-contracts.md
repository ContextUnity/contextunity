# ContextCore (The Kernel) Core Contracts

This document describes the design, directory layout, and contract invariants of the ContextCore (kernel) package.

## Role & Layout
ContextCore provides the unified types, config validation, exception mapping, security intercepts, and public gRPC stubs shared across all service layers.

```
packages/core/src/contextunity/core/
├── manifest/                    # Declarative Layer (project manifests)
│   ├── models.py                # ContextUnityProject Pydantic models
│   ├── router.py                # RouterNode, RouterEdge, GraphConfig models
│   ├── generators.py            # ArtifactGenerator (manifest -> bundles)
│   └── helpers.py               # parse_tool_ref and other utilities
│
├── sdk/                         # Runtime Layer (SDK client + bootstrap)
│   ├── bootstrap/               # Project bootstrap logic
│   │   ├── api.py               # bootstrap_standalone(), bootstrap_django()
│   │   ├── client.py            # Client factory
│   │   ├── helpers.py           # Bootstrap helpers
│   │   ├── loop.py              # Event loop management
│   │   └── manifest.py          # Manifest-driven bootstrap
│   ├── clients/                 # Service clients
│   │   ├── brain/               # BrainClient (base, knowledge, memory, traces)
│   │   ├── router/              # RouterClient (sync, async, base)
│   │   ├── shield.py            # ShieldClient
│   │   └── worker.py            # WorkerClient
│   ├── streaming/               # BiDi streaming
│   │   ├── bidi.py              # ToolExecutorStream transport
│   │   └── heartbeat.py         # Stream heartbeat
│   ├── config.py                # ProjectBootstrapConfig (validated env)
│   ├── identity.py              # get_project_id(), get_tenant_id()
│   ├── contextunit.py           # ContextUnit (Pydantic model)
│   ├── models.py                # SecurityScopes, UnitMetrics, CotStep, SearchResult
│   ├── prompt_integrity.py      # Prompt versioning + OSS HMAC signing
│   ├── toolkit.py               # FederatedToolkit base class
│   └── tools.py                 # @federated_tool decorator
│
├── authz/                       # Unified Authorization Engine
│   ├── engine.py                # authorize(), AuthzDecision, VerifiedAuthContext
│   ├── access_manager.py        # AccessManager
│   └── context.py               # AuthContext
│
├── security/                    # Security Infrastructure
│   └── interceptors.py          # ServicePermissionInterceptor (base)
│
├── permissions/                 # Permission Registry
│   ├── constants.py             # Permissions class, NAMESPACE_PROFILES
│   ├── inheritance.py           # PERMISSION_INHERITANCE, expand_permissions
│   ├── access.py                # has_tool_access, has_graph_access, etc.
│   ├── policy.py                # Permission policies
│   └── validation.py            # Permission validation
│
├── token_utils/                 # Token utilities package
│   ├── serialization.py         # serialize_token, parse_token_string
│   ├── grpc.py                  # gRPC metadata extraction
│   ├── http.py                  # HTTP header extraction
│   └── public_key.py            # Public key utility
│
├── tokens.py                    # ContextToken, TokenBuilder
├── signing.py                   # SigningBackend, HmacBackend, SessionTokenBackend
├── ed25519.py                   # Ed25519Backend
├── config.py                    # SharedConfig, SharedSecurityConfig
├── logging.py                   # setup_logging, get_contextunit_logger
├── exceptions.py                # ContextUnityError hierarchy, ErrorRegistry
├── discovery.py                 # Redis-based service registration
├── grpc_utils.py                # Channel creation, TLS
├── interfaces.py                # BaseTransformer ABCs
│
├── cli/                         # CLI tools
│   ├── main.py                  # CLI entrypoint
│   ├── mint.py                  # Key generation CLI
│   └── validate.py              # Manifest validation CLI
│
├── *_pb2.py                     # Generated: gRPC stubs (7 protos)
└── *_pb2_grpc.py                # Generated: gRPC stubs
```

---

## Core Service Architecture Pattern
Every ContextUnity project MUST follow this integration pattern:

```
┌─────────────────────────────────────────┐
│           YOUR PROJECT                  │
│  (Temporal Worker + UI/Bot)             │
└─────────────────────────────────────────┘
              │           │
              ▼           ▼
┌──────────────────┐  ┌──────────────────┐
│  CONTEXT ROUTER  │  │    TEMPORAL      │
│  (LLM Logic)     │  │  (Orchestration) │
│  - Graphs        │  │  - Schedules     │
│  - Agents        │  │  - History       │
└──────────────────┘  └──────────────────┘
              │
              ▼
┌─────────────────────────────────────────┐
│           CONTEXT BRAIN                 │
│  (Data Storage)                         │
│  - PostgreSQL + pgvector                │
│  - Modular schema per project           │
└─────────────────────────────────────────┘
```
1. **Router** = All LLM/AI logic (graphs, agents, prompts)
2. **Brain** = All data storage (vectors, facts, posts)
3. **Temporal** = All workflow orchestration (not manual scheduling)
4. **Your Project** = Activities, UI, and project-specific config

---

## Type & Contract Boundaries

Canonical L0–L4 layering (`WireValue` → `JsonValue` → `ContextUnitPayload` → Pydantic),
honest guards, SDK inheritance rules, and the lessons log from the core typing sweep:

→ **[type-boundaries.md](type-boundaries.md)**

Agents **must** read that doc and follow `.agents/skills/contract-boundaries/SKILL.md`
before any typing, payload, or boundary change.

---

## Exception Hierarchy (`contextcore.exceptions`)
ContextCore acts as the single source of truth for all ContextUnity exceptions.

### Key exports
```python
from contextunity.core.exceptions import (
    ContextUnityError,      # Base for ALL service errors
    SecurityError,          # Auth/token failures → PERMISSION_DENIED
    StorageError,           # DB errors → UNAVAILABLE
    ModelError,             # LLM failures → INTERNAL
    grpc_error_handler,     # Decorator for unary gRPC methods
    grpc_stream_error_handler,  # Decorator for streaming gRPC methods
    error_registry,         # Code → exception class mapping
    register_error,         # Decorator for custom errors
)
```

### Service Pattern
Services define ONLY their local base class (no local re-exports):
```python
# In cu/brain/core/exceptions.py (entire file):
from contextunity.core.exceptions import ContextUnityError
class ContextbrainError(ContextUnityError): pass

# All shared exceptions import from contextunity.core directly:
from contextunity.core.exceptions import StorageError, grpc_error_handler
```

### gRPC Handler Usage
```python
from contextunity.core.exceptions import grpc_error_handler

class BrainService:
    @grpc_error_handler  # Auto-maps exceptions to gRPC status codes
    async def Search(self, request, context):
        ...
```

---

## Configuration Enums Constraints (`use_enum_values=True`)
Because `SharedConfig` uses `use_enum_values = True`, accessing Enum-typed fields (like `log_level`) will **always return a raw `str`**, not an Enum instance.
```python
# ❌ FORBIDDEN: Will raise AttributeError ("str has no attribute value")
self.log_level = shared_config.log_level.value

# ✅ REQUIRED: Direct assignment
self.log_level = shared_config.log_level
```

---

## Native LLM SDKs
**Never use `langchain-openai` (or similar heavy wrappers) inside LLM provider implementations.**
Service providers MUST use the native `openai` / `langfuse.openai` SDK directly to avoid dependency conflicts, simplify Pydantic V2 upgrades, and maintain zero-overhead HTTP communication.
- ALWAYS use `_openai_compat.build_native_openai_messages(request)` to parse `ContextUnit`.

---

## Proto Import Fixes
When running `grpc_tools.protoc`, you MUST fix the generated relative imports in python files:
```bash
sed -i 's/^import \([a-z_]*\)_pb2 as/from . import \1_pb2 as/' src/contextunity.core/*_pb2_grpc.py
```
