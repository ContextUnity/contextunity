

# ==========================================================================
# FILE: docs/website/src/content/docs/architecture.md
# ==========================================================================

---
title: Architecture
description: How the ContextUnity ecosystem connects and communicates.
---

ContextUnity is a **service mesh** of modular Python services communicating over **gRPC**. Each service has a single responsibility and shares types through `ContextCore`.

## Ecosystem Map

![architecture-ecosystem](../../assets/diagrams/architecture-ecosystem.svg)

## Communication Pattern

All inter-service communication uses the **ContextUnit** protocol. Every RPC call carries a typed Pydantic envelope with:
- **Payload** — domain-specific data (`google.protobuf.Struct`)
- **Provenance** — ordered trace of processing stages
- **Security** — scopes for access control
- **Tracing** — `trace_id` and `parent_unit_id` for distributed observability

![architecture-sequence](../../assets/diagrams/architecture-sequence.svg)

## Service Roles

| Service | Role | Protocol | License |
|---------|------|----------|---------|
| **ContextCore** | Shared kernel — types, protos, tokens, config | dependency | Apache 2.0 |
| **ContextRouter** | Agent orchestration — LangGraph, tool dispatch | gRPC server | Apache 2.0 |
| **ContextBrain** | Knowledge — vectors, memory, taxonomy, RAG | gRPC server | Apache 2.0 |
| **ContextWorker** | Workflows — Temporal, schedules, agents | gRPC server | Apache 2.0 |
| **ContextShield** | Security — token signing, prompt filtering | gRPC server | Commercial |
| **ContextZero** | Privacy — PII masking, persona engine | middleware | Commercial |
| **ContextCommerce** | E-commerce — PIM, product matching, enrichment | Django app | Commercial |
| **ContextView** | Observability — dashboard, traces, admin | Django app | Commercial |

## Technology Stack

- **Language:** Python 3.13+
- **Inter-service:** gRPC with Protocol Buffers
- **Agent Framework:** LangGraph (LangChain)
- **Database:** PostgreSQL 16+ with pgvector and ltree extensions
- **Task Engine:** Temporal.io
- **LLM Providers:** OpenAI, Anthropic Claude, Google Vertex AI, Groq, Perplexity
- **Package Management:** uv
- **Configuration:** Pydantic BaseModel with `get_core_config()` singleton (env + YAML merge)


# ==========================================================================
# FILE: docs/website/src/content/docs/brain/configuration.md
# ==========================================================================

---
title: Brain Configuration
description: Environment variables and settings for ContextBrain.
---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `BRAIN_DATABASE_URL` | — | PostgreSQL connection string (required) |
| `BRAIN_PORT` | `50051` | gRPC server port |
| `BRAIN_SCHEMA` | `brain` | PostgreSQL schema name |
| `BRAIN_TENANTS` | — | Comma-separated list of allowed tenants |
| `BRAIN_NEWS_ENGINE` | `false` | Enable news engine tables |
| `EMBEDDER_TYPE` | auto | `openai` or `local` (auto-selects based on API key) |
| `PGVECTOR_DIM` | `1536` | Vector dimensions (must match embedder) |
| `OPENAI_API_KEY` | — | Required for OpenAI embeddings |
| `OPENAI_EMBEDDING_MODEL` | `text-embedding-3-small` | OpenAI embedding model |

## Database Setup

```bash
# Create database
createdb brain

# Enable required extensions
psql brain -c "CREATE EXTENSION IF NOT EXISTS vector;"
psql brain -c "CREATE EXTENSION IF NOT EXISTS ltree;"

# Initialize schema
uv run python scripts/init_db.py
```

:::caution[Dimension Mismatch]
Database schema must match embedding dimensions:
- OpenAI `text-embedding-3-small` → 1536 dims
- OpenAI `text-embedding-3-large` → 3072 dims
- Local SentenceTransformers → 768 dims

After changing embedder, run `uv run alembic upgrade head`.
:::

## Running

```bash
# Start gRPC server
uv run python -m contextunity.brain
```

## Database Roles

| Role | RLS | Purpose |
|------|-----|---------|
| `brain_app` | Enforced | Used by ContextBrain service |
| `brain_admin` | Bypassed | Used by ContextView dashboard |

The `brain_app` role has Row-Level Security enforced. Wildcard `'*'` tenant is available for admin access via ContextView.


# ==========================================================================
# FILE: docs/website/src/content/docs/brain/knowledge.md
# ==========================================================================

---
title: Knowledge Store
description: Vector storage, semantic search, and knowledge management in ContextBrain.
---

ContextBrain's knowledge store uses PostgreSQL with pgvector for dense vector embeddings and full-text search for keyword matching.

## Storage Architecture

![brain-knowledge](../../../assets/diagrams/brain-knowledge.svg)

## Mixin-Based Store

Instead of creating massive, monolithic classes to handle all Postgres operations, ContextBrain utilizes a **mixin pattern**. This allows developers to easily extend the database capabilities (e.g., adding a new `AnalyticsMixin`) without modifying the core connection pool logic.

```python
class PostgresKnowledgeStore(
    BaseStore,         # Connection pool management
    SearchMixin,       # Vector + full-text search
    GraphMixin,        # Knowledge graph CRUD
    EpisodeMixin,      # Episodic memory management
    TaxonomyMixin,     # Taxonomy operations
):
    pass
```

## Upserting Knowledge

```python
from contextunity.core import ContextUnit, brain_pb2_grpc, contextunit_pb2

stub = brain_pb2_grpc.BrainServiceStub(channel)

# Store knowledge — domain data goes in payload
unit = ContextUnit(
    payload={
        "tenant_id": "my_project",
        "content": "PostgreSQL is a relational database...",
        "source_type": "document",
        "metadata": {"source": "docs", "page": 42},
    },
    provenance=["client:upsert"],
)
response_pb = stub.Upsert(unit.to_protobuf(contextunit_pb2))
```

## Querying

When querying, ContextBrain expects a `ContextUnit`. It performs dense vector comparisons (Cosine Similarity) via `pgvector` and returns a stream of highly relevant context chunks that the Router can inject into the LLM prompt.

```python
unit = ContextUnit(
    payload={
        "tenant_id": "my_project",
        "query": "How does PostgreSQL handle concurrency?",
        "top_k": 10,
    },
)

# QueryMemory returns a stream of ContextUnit
for result_pb in stub.QueryMemory(unit.to_protobuf(contextunit_pb2)):
    result = ContextUnit.from_protobuf(result_pb)
    print(result.payload)
```

## Embedding Providers

| Provider | Model | Dimensions | Speed |
|----------|-------|------------|-------|
| **OpenAI** | `text-embedding-3-small` | 1536 | Fast (API) |
| **OpenAI** | `text-embedding-3-large` | 3072 | Fast (API) |
| **Local** | SentenceTransformers | 768 | No API needed |

:::caution
Database schema dimensions must match your embedder. After changing providers, run `uv run alembic upgrade head`.
:::

## Multi-Tenant Isolation

Security is enforced physically at the database level. As defined in the [ContextUnity Security Scope](../../core/security-scope/), ContextBrain sets PostgreSQL session variables to enforce Row-Level Security (RLS).

Even if a malicious query escapes string formatting, the Postgres Kernel will drop any rows that do not match the required `tenant_id` and `user_id`.

```python
async with store.tenant_connection(tenant_id, user_id) as conn:
    # All queries automatically filtered by tenant and user
    results = await conn.search(query_embedding, limit=10)
```

The `tenant_connection()` context manager:
- Sets `app.current_tenant` and `app.current_user` on every connection from the pool
- Fails closed — empty `tenant_id` raises `ValueError`
- Enforced at the database level via dual-dimensional RLS policies


# ==========================================================================
# FILE: docs/website/src/content/docs/brain/memory.md
# ==========================================================================

---
title: Memory System
description: Episodic and entity memory for AI agent context management.
---

ContextBrain provides three types of memory for AI agents:

## Memory Types

![brain-memory-types](../../../assets/diagrams/brain-memory-types.svg)

### Semantic Memory
Long-term knowledge stored as vector embeddings. This is the main knowledge store — documents, articles, product descriptions, etc. Queried via `QueryMemory`.

### Episodic Memory
Conversation history. Each turn is stored as an episode linked to a session:

```python
from contextunity.core import ContextUnit, contextunit_pb2

# Add a conversation turn
unit = ContextUnit(payload={
    "tenant_id": "my_project",
    "session_id": "conv_abc123",
    "role": "user",
    "content": "What is RAG?",
})
stub.AddEpisode(unit.to_protobuf(contextunit_pb2))

unit = ContextUnit(payload={
    "tenant_id": "my_project",
    "session_id": "conv_abc123",
    "role": "assistant",
    "content": "RAG stands for Retrieval-Augmented Generation...",
})
stub.AddEpisode(unit.to_protobuf(contextunit_pb2))
```

Episodic memory is scoped by `session_id` and `tenant_id`, enabling agents to recall previous conversation context.

### Entity Memory
Persistent facts about entities (users, organizations, preferences):

```python
# Store a user preference
unit = ContextUnit(payload={
    "tenant_id": "my_project",
    "entity_id": "user_123",
    "fact_type": "preference",
    "key": "language",
    "value": "Ukrainian",
})
stub.UpsertFact(unit.to_protobuf(contextunit_pb2))
```

Entity facts persist across sessions and are automatically injected into agent context when relevant.

## Memory in the Agent Loop

![brain-memory-sequence](../../../assets/diagrams/brain-memory-sequence.svg)


# ==========================================================================
# FILE: docs/website/src/content/docs/brain/nlp.md
# ==========================================================================

---
title: NLP Enrichment
description: Local NER, topic extraction, and zero-shot classification pipelines in ContextBrain.
---

ContextBrain enriches documents during ingestion using local NLP pipelines — no LLM calls required unless explicitly configured.

## Pipelines

| Pipeline | Library | Purpose | Model |
|----------|---------|---------|-------|
| **NER** | spaCy | Entity extraction (ORG, GPE, PERSON, etc.) | `en_core_web_sm` |
| **Topics** | KeyBERT | Keyword/topic extraction | `all-MiniLM-L6-v2` |
| **Classification** | sentence-transformers | Zero-shot categorization | `all-MiniLM-L6-v2` |

All pipelines are **local** (no external API calls) and **optional** (degrade gracefully if dependencies are missing).

## Zero-Shot Classification

Documents are automatically classified against 12 predefined domain labels:

`commerce`, `infrastructure`, `security`, `documentation`, `data engineering`,
`machine learning`, `web development`, `devops`, `api design`, `database`,
`observability`, `testing`

Custom labels can be provided per use case:

```python
from contextunity.brain.service.nlp import NLPEnricher

enricher = NLPEnricher(category_labels=["finance", "healthcare", "legal"])
result = enricher.enrich("Patient records must comply with HIPAA regulations.")
print(result.top_category)  # "healthcare"
```

## IntelligenceHub

`IntelligenceHub` is the enrichment coordinator that orchestrates all NLP pipelines during ingestion. It falls back to regex-based extractors if NLP dependencies are not installed:

```python
from contextunity.brain.modules.intelligence.hub import IntelligenceHub

hub = IntelligenceHub()
result = await hub.enrich_content(text)
# result keys: entities, keyphrases, keywords, topics, language
```

The hub is invoked automatically during document ingestion via `IngestionService._enrich_metadata()`.

## Installation

NLP libraries are optional extras:

```bash
# Install NLP support
uv pip install contextunity-brain[nlp]

# Download spaCy model
uv run python -m spacy download en_core_web_sm
```

Without these dependencies, Brain still functions — enrichment simply returns empty results and logs a warning.

## Embedding Cache

Brain caches all computed embeddings to avoid redundant API calls:

```
Query text → sha256 hash → cache key
      ↓
┌─────────────┐     ┌──────────────┐
│ Redis Cache │ ──▶ │ Return cached │
│ (primary)   │ HIT │ embedding    │
└─────────────┘     └──────────────┘
      │ MISS
      ▼
┌──────────────┐     ┌──────────────┐
│ In-Memory    │ ──▶ │ Return cached │
│ LRU (2048)   │ HIT │ embedding    │
└──────────────┘     └──────────────┘
      │ MISS
      ▼
┌──────────────┐     ┌──────────────┐
│ OpenAI API   │ ──▶ │ Store in both│
│ (or local)   │     │ caches + ret │
└──────────────┘     └──────────────┘
```

### Cache Details

| Property | Value |
|----------|-------|
| **Redis key format** | `emb:{sha256_of_model:text}` (~20 KB per entry) |
| **TTL** | 7 days (configurable via `EmbeddingCache.TTL_SECONDS`) |
| **Fallback** | In-memory dict (max 2048 entries) if Redis is down |
| **Stats logging** | Every 50 requests with hit rate percentage |
| **Config** | `REDIS_URL` environment variable |

```python
from contextunity.brain.service.embedders import get_embedding_cache

cache = get_embedding_cache()
print(cache.stats)  # {'hits': 45, 'misses': 5, 'hit_rate': '90%'}
```


# ==========================================================================
# FILE: docs/website/src/content/docs/brain/rag.md
# ==========================================================================

---
title: RAG Pipeline
description: Retrieval-Augmented Generation architecture in ContextBrain.
---

ContextBrain provides the retrieval backend for RAG. ContextRouter's [Cortex Pipeline](/router/cortex/) orchestrates the full RAG flow, while Brain handles the storage and search.

## RAG Architecture

![brain-rag](../../../assets/diagrams/brain-rag.svg)

## Hybrid Search

Brain combines two search strategies:

### 1. Vector Similarity (Dense)
Semantic search using pgvector cosine similarity:
```sql
SELECT content, embedding <=> query_embedding AS distance
FROM knowledge
WHERE tenant_id = $1
ORDER BY embedding <=> query_embedding
LIMIT $2;
```

### 2. Full-Text Search (Sparse)
Keyword matching using PostgreSQL tsvector:
```sql
SELECT content, ts_rank(search_vector, plainto_tsquery($1)) AS rank
FROM knowledge
WHERE search_vector @@ plainto_tsquery($1)
ORDER BY rank DESC;
```

Results from both paths are merged and reranked.

## Ingestion

The ingestion pipeline in `cu/brain/ingestion/rag/` handles:

1. **Document processing** — split, chunk, clean
2. **Embedding generation** — via configured embedder (OpenAI or local)
3. **Storage** — vector + metadata into PostgreSQL
4. **Taxonomy classification** — automatic category assignment

## News Engine

Brain also supports a specialised news engine:

```python
from contextunity.core import ContextUnit, contextunit_pb2

# Store news fact
unit = ContextUnit(payload={
    "tenant_id": "my_project",
    "title": "AI Breakthrough",
    "content": "Researchers achieved...",
    "category": "technology",
    "source_url": "https://...",
})
stub.UpsertNewsItem(unit.to_protobuf(contextunit_pb2))

# Retrieve news (streaming)
unit = ContextUnit(payload={
    "tenant_id": "my_project",
    "category": "technology",
    "limit": 10,
})
for item_pb in stub.GetNewsItems(unit.to_protobuf(contextunit_pb2)):
    item = ContextUnit.from_protobuf(item_pb)
    print(item.payload)
```


# ==========================================================================
# FILE: docs/website/src/content/docs/brain/security.md
# ==========================================================================

---
title: Security & Authorization
description: Multi-tenant isolation, permission interceptors, and Row-Level Security in ContextBrain.
---

ContextBrain enforces security at multiple layers. No data operation can bypass tenant isolation.

## Two-Layer Defense

### Layer 1: gRPC Permission Interceptor

`BrainPermissionInterceptor` maps every RPC method to a required permission before the handler executes:

```python
RPC_PERMISSION_MAP = {
    # Knowledge
    "Search": Permissions.BRAIN_READ,
    "Upsert": Permissions.BRAIN_WRITE,
    "GraphSearch": Permissions.BRAIN_READ,
    "CreateKGRelation": Permissions.BRAIN_WRITE,
    # Memory
    "AddEpisode": Permissions.MEMORY_WRITE,
    "GetRecentEpisodes": Permissions.MEMORY_READ,
    "UpsertFact": Permissions.MEMORY_WRITE,
    "GetUserFacts": Permissions.MEMORY_READ,
    # Traces
    "LogTrace": Permissions.TRACE_WRITE,
    "GetTraces": Permissions.TRACE_READ,
}
```

Unmapped RPCs log a warning and are denied by default.

### Layer 2: Handler Authorization

Inside each handler, `validate_token_for_read()` / `validate_token_for_write()` enforce tenant binding:

```python
from contextunity.brain.service.helpers import validate_token_for_read

async def Search(self, request, context):
    token = validate_token_for_read(context, params.tenant_id)
    # Token validated: possesses 'brain:read' AND can access this tenant
```

## Domain Permissions

| Domain | Read | Write |
|--------|------|-------|
| Knowledge | `brain:read` | `brain:write` |
| Memory | `memory:read` | `memory:write` |
| Traces | `trace:read` | `trace:write` |
| Commerce | `brain:read` | `brain:write` |
| News | `brain:read` | `brain:write` |

## Row-Level Security (PostgreSQL)

Even if application-level checks are circumvented, PostgreSQL RLS prevents cross-tenant data leakage. Every database operation sets session scope:

```sql
SET LOCAL app.current_tenant = '{tenant_id}';
SET LOCAL app.current_user = '{user_id}';
```

### Database Roles

| Role | RLS | Purpose |
|------|-----|---------|
| `brain_app` | **Enforced** | Used by ContextBrain service |
| `brain_admin` | **Bypassed** | Used by ContextView dashboard |

The `brain_app` role has Row-Level Security enforced. Only `brain_admin` can bypass it (wildcard `'*'` tenant for dashboard access).

## Error Handling

Brain uses `@grpc_error_handler` to automatically map exceptions to gRPC status codes:

| Exception | gRPC Status | Description |
|-----------|-------------|-------------|
| `StorageError` | `UNAVAILABLE` | Database query or connection failure |
| `SecurityError` | `PERMISSION_DENIED` | Token validation failure |
| `ValidationError` | `INVALID_ARGUMENT` | Invalid request parameters |
| `ContextbrainError` | `INTERNAL` | Unclassified service error |

```python
from contextunity.core.exceptions import grpc_error_handler

@grpc_error_handler
async def Search(self, request, context):
    # Exceptions auto-mapped to gRPC status codes
    ...
```


# ==========================================================================
# FILE: docs/website/src/content/docs/brain/taxonomy.md
# ==========================================================================

---
title: Taxonomy & Ontology
description: ltree-based hierarchical classification and AI-powered categorization.
---

ContextBrain manages hierarchical taxonomies using PostgreSQL's `ltree` extension for efficient tree operations.

## Taxonomy Structure

Taxonomies are tree-structured category hierarchies:

```
Electronics
├── Smartphones
│   ├── Apple
│   └── Samsung
├── Laptops
│   ├── Gaming
│   └── Ultrabooks
└── Audio
    ├── Headphones
    └── Speakers
```

Stored as ltree paths: `Electronics.Smartphones.Apple`

## gRPC Operations

### Upserting Taxonomy

```python
from contextunity.core import ContextUnit, contextunit_pb2

unit = ContextUnit(payload={
    "tenant_id": "my_project",
    "domain": "products",
    "entries": [
        {
            "path": "Electronics.Smartphones.Apple",
            "label": "Apple",
            "canonical_name": "Apple iPhone",
        },
    ],
})
stub.UpsertTaxonomy(unit.to_protobuf(contextunit_pb2))
```

### Querying Taxonomy

```python
unit = ContextUnit(payload={
    "tenant_id": "my_project",
    "domain": "products",
})

for entry_pb in stub.GetTaxonomy(unit.to_protobuf(contextunit_pb2)):
    entry = ContextUnit.from_protobuf(entry_pb)
    print(entry.payload)
```

## Knowledge Graph Relations

Brain stores typed relationships between entities:

```python
unit = ContextUnit(payload={
    "tenant_id": "my_project",
    "source": "Positive Mental Attitude",
    "target": "Success",
    "relation_type": "CAUSES",
    "metadata": {"confidence": 0.92},
})
stub.CreateKGRelation(unit.to_protobuf(contextunit_pb2))
```

Relations are used during RAG retrieval to inject background facts into the generation prompt (see [Cortex Pipeline](/router/cortex/)).

## Ontology Filtering

An `ontology.json` configuration defines which relation types are surfaced during runtime:

```json
{
  "runtime_fact_labels": ["CAUSES", "REQUIRES", "ENABLES"],
  "hidden_labels": ["INTERNAL_LINK", "DEBUG"]
}
```

Only relations with labels in `runtime_fact_labels` are returned as graph facts during retrieval.


# ==========================================================================
# FILE: docs/website/src/content/docs/concepts/contexttoken.md
# ==========================================================================

---
title: ContextToken Security
description: Capability-based authorization tokens for zero-trust inter-service communication.
---

**ContextToken** is the authorization mechanism for the entire ContextUnity ecosystem. It implements a **capability-based** security model where each token carries specific permissions, tenant scoping, and identity information.

## Token Structure

`ContextToken` is a frozen dataclass:

```python
from contextunity.core.tokens import ContextToken

@dataclass(frozen=True)
class ContextToken:
    token_id: str                          # Unique identifier for audit provenance
    permissions: tuple[str, ...] = ()      # Capabilities (e.g., "catalog:read")
    allowed_tenants: tuple[str, ...] = ()  # Tenant IDs (empty = admin/all)
    exp_unix: float | None = None          # Expiration timestamp
    revocation_id: str | None = None       # For instant revocation
    user_id: str | None = None             # Human user identity
    agent_id: str | None = None            # Executing agent identity
    user_namespace: str = "default"        # Access tier: free, pro, admin, system
```

## Creating Tokens

Tokens are created via `TokenBuilder.mint_root()`:

```python
from contextunity.core.tokens import TokenBuilder

builder = TokenBuilder()

token = builder.mint_root(
    user_ctx={},
    permissions=["brain:read", "brain:write", "router:dispatch"],
    ttl_s=3600,
    allowed_tenants=["my_project"],
    user_id="user_123",
    agent_id="rag-agent",
    user_namespace="pro",
)
```

## Token Validation

```python
# Check specific permission
token.has_permission("brain:read")  # True

# Check tenant access
token.can_access_tenant("my_project")  # True
token.can_access_tenant("other")       # False

# Check expiration
token.is_expired()  # False (if TTL hasn't elapsed)

# Check against ContextUnit security scopes
token.can_read(unit.security)   # Checks read scopes
token.can_write(unit.security)  # Checks write scopes
```

## Token Attenuation (Delegation)

Child tokens can only have **fewer** permissions than the parent:

```python
child_token = builder.attenuate(
    token,
    permissions=["brain:read"],    # Subset of parent's permissions
    ttl_s=600,                     # Shorter TTL
    agent_id="tool-agent",         # New agent identity
)
# user_id, user_namespace, allowed_tenants are inherited and CANNOT be expanded
```

## Permission Model

Permissions follow the `service:action` or `domain:action` format:

| Permission | Description |
|-----------|-------------|
| `brain:read` | Query knowledge, memory, taxonomy |
| `brain:write` | Upsert knowledge, add episodes |
| `catalog:read` | Read product catalog |
| `product:write` | Modify product data |
| `router:dispatch` | Send requests to Router |
| `data:read` | Default read permission |
| `data:write` | Default write permission |

## Three-Layer Security Model

ContextUnity enforces security at three independent layers:

![concepts-contexttoken](../../../assets/diagrams/concepts-contexttoken.svg)

### Layer 1 — Token Validation Interceptor
Every gRPC call must include a valid token in metadata. The interceptor:
- Extracts the token from gRPC metadata
- Verifies the cryptographic signature (HmacBackend or SessionTokenBackend — auto-detected)
- Checks `is_expired()`
- Rejects unsigned/expired/malformed tokens

### Layer 2 — Permission Check
Each service validates permissions per RPC method:
- `has_permission("brain:read")` for `QueryMemory`
- `can_access_tenant(tenant_id)` for tenant scoping
- `can_read(unit.security)` / `can_write(unit.security)` for ContextUnit access

### Layer 3 — Database Row-Level Security
PostgreSQL RLS ensures data isolation even if application logic is bypassed.

## Multi-Tenant Isolation

```python
# Token scoped to specific tenants
token = builder.mint_root(
    user_ctx={},
    permissions=["brain:read"],
    ttl_s=3600,
    allowed_tenants=["project_alpha", "project_beta"],
)

token.can_access_tenant("project_alpha")  # ✅ True
token.can_access_tenant("project_gamma")  # ❌ False

# Admin token (empty allowed_tenants = access all)
admin_token = builder.mint_root(
    user_ctx={},
    permissions=["brain:read"],
    ttl_s=3600,
    allowed_tenants=[],  # Admin — unrestricted
)
admin_token.can_access_tenant("any_tenant")  # ✅ True
```

## Signing Backends

Security is **always on** — the backend is auto-detected from environment:

| Backend | Use Case | Configuration |
|---------|----------|---------------|
| **SessionTokenBackend** | Enterprise (via contextunity.shield) | `services.shield.enabled` in manifest + `CU_SHIELD_GRPC_URL` |
| **HmacBackend** | Open Source, per-project | Shield disabled + `CU_PROJECT_SECRET` |

:::note
There is no way to disable security. `set_signing_backend()` is called once at bootstrap, and `get_signing_backend()` returns the cached singleton for all subsequent operations.
:::


# ==========================================================================
# FILE: docs/website/src/content/docs/concepts/contextunit.md
# ==========================================================================

---
title: ContextUnit Protocol
description: The universal data envelope for all gRPC communication in ContextUnity.
---

**ContextUnit** is the atomic data contract for all interactions across the ContextUnity ecosystem. Every gRPC call — whether Router querying Brain, Worker triggering a workflow, or an external client connecting — uses `ContextUnit` as its transport envelope.

## Protocol Buffer Definition

```protobuf
message ContextUnit {
    string unit_id = 1;                        // UUIDv4 (auto-generated)
    string trace_id = 2;                       // Cross-service trace ID
    string parent_unit_id = 3;                 // Optional parent reference
    Modality modality = 4;                     // text / audio / spatial / image
    google.protobuf.Struct payload = 5;        // Domain-specific data
    repeated string provenance = 6;            // Data journey labels
    repeated CotStep chain_of_thought = 7;     // Reasoning steps
    UnitMetrics metrics = 8;                   // Performance telemetry
    SecurityScopes security = 9;               // Access control scopes
    google.protobuf.Timestamp created_at = 10; // Creation timestamp
}
```

## Data Flow

![concepts-contextunit](../../../assets/diagrams/concepts-contextunit.svg)

Every service that touches the data **extends the provenance** — never replaces it. This creates a complete audit trail across the entire system.

## Python SDK Usage

Always use the Pydantic wrapper, never raw Protobuf constructors:

```python
from contextunity.core import ContextUnit, contextunit_pb2

# ✅ Correct — Pydantic model with type safety
unit = ContextUnit(
    payload={"query": "What is RAG?", "top_k": 5},
    provenance=["client:search"],
)

# Serialize for gRPC transport
proto = unit.to_protobuf(contextunit_pb2)

# Deserialize from gRPC response
unit = ContextUnit.from_protobuf(response_proto)
```

:::danger[Never use raw Protobuf]
```python
# ❌ Forbidden — bypasses validation, fails CI conformance checks
unit = contextunit_pb2.ContextUnit()
unit.payload.update({"status": "success"})
```
:::

## Provenance Rules

Provenance is an ordered list of labels showing where data has traveled. Format: `service:action` or `service:subsystem:action`.

```python
# When creating a new unit from a parent
response = ContextUnit(
    payload=result_data,
    parent_unit_id=incoming_unit.unit_id,
    trace_id=incoming_unit.trace_id,
    provenance=list(incoming_unit.provenance) + ["myservice:process"],
)
```

### Common Provenance Labels

| Label | Meaning |
|-------|---------|
| `client:api` | External API client |
| `router:dispatch` | Router dispatcher processed |
| `brain:query` | Brain vector search |
| `brain:upsert` | Brain knowledge storage |
| `worker:harvest` | Worker harvesting workflow |
| `commerce:enrich` | Commerce enrichment |
| `zero:anonymize` | cu.zero PII masking |

## Error Handling

Even in error paths, ContextUnit must carry a valid payload:

```python
try:
    result = await process(unit)
except Exception as e:
    return ContextUnit(
        payload={"error": str(e), "code": "PROCESSING_FAILED"},
        provenance=list(unit.provenance) + ["service:error"],
        parent_unit_id=unit.unit_id,
        trace_id=unit.trace_id,
    )
```

## Conformance

As of February 2026, all services enforce **100% ContextUnit conformance**. The `test_architecture_conformance.py` scanner in integration tests checks:

- No raw `contextunit_pb2.ContextUnit()` constructors
- Every `ContextUnit()` has a `provenance` argument
- All mutated responses extend (not replace) provenance
- Error responses carry structured `payload`


# ==========================================================================
# FILE: docs/website/src/content/docs/concepts/glossary.md
# ==========================================================================

---
title: Glossary
description: Core concepts and terminology used across the ContextUnity service mesh.
---

This glossary defines the foundational concepts and unified vocabulary used across the ContextUnity repository. For deeper dives, follow the cross-reference links attached to each definition.

## Architecture Elements

### B2B / Tenant Isolation
The separation of data and operational scope between different organizations (Tenants) within the same centralized database/service. In ContextUnity, this is strictly enforced by PostgreSQL Row-Level Security (RLS) linked to the `ContextToken`.
*See: [ContextUnity Security Scope](../core/security-scope/)*

### B2C / User Isolation
The fine-grained separation of data between individual users *within* the same tenant (e.g. personal medical records inside a hospital's namespace). Enforced via dual-dimensional PostgreSQL RLS (`app.current_user`).

### mTLS (Mutual TLS)
A zero-trust networking concept where **both** the client and the server cryptographically prove their identity using physical certificates before establishing a TCP connection.
*See: [Transport Security](../core/security-scope/#mutual-tls-mtls--zero-trust-contextshield)*

## Protocol & Execution

### ContextUnit
The universal data transfer object (DTO) that flows between all ContextUnity services. It standardizes payloads, tracking metadata, trace provenance, and context states, acting as the single 'blood cell' of the platform's nervous system.
*See: [ContextUnit Protocol](./contextunit/)*

### ContextToken
A stateless, cryptographically signed JSON Web Token-like structure that carries authentication, permissions, and tenant scope. It eliminates the need for database lookups during service-to-service communication.
*See: [ContextToken Security](./contexttoken/)*

### RLM (Recursive Language Model)
An inference strategy where an LLM recursively calls itself within a sandboxed REPL environment to decompose complex tasks, overcome context limitations, and execute tools dynamically.

### Interceptor
A gRPC middleware component that executes before or after an RPC call. ContextUnity relies heavily on interceptors for automatic token decryption, validation, and permissions enforcement (`ServicePermissionInterceptor`).
*See: [Security Integration](../core/security/)*

## Services (The Mesh)

### ContextRouter (Mind)
The central intelligence component of the ecosystem. It orchestrates agentic workflows (via Pydantic AI and LangGraph), executes recursive tool calling (RLM), and coordinates requests across the mesh.
*See: [ContextRouter Overview](../router/)*

### ContextBrain (Memory)
The semantic memory, knowledge graph, and vector database backing the ecosystem. It provides hybrid RAG search and episodic memory storage, using PostgreSQL (`pgvector` / `ltree`).
*See: [ContextBrain Overview](../brain/)*

### ContextCore (Kernel)
The shared foundation of the ecosystem. It provides the unified `ContextUnit` protocol, token validation structures, typing, gRPC contracts (`.proto`), and basic logging/configuration utilities.
*See: [ContextCore Overview](../core/)*

### ContextShield (Security)
The enterprise security layer. It provides zero-trust KMS (Key Management) backing for token signing, gRPC Vault APIs for managing application secrets, and the AI Firewall for Prompt Injection defense.
*See: [ContextShield Overview](../shield/)*

### ContextZero (Privacy / Gateway)
The privacy and anonymization proxy. It redacts Personally Identifiable Information (PII) before requests hit LLM providers and replaces them upon return. It acts as the API Gateway for external REST traffic.
*See: [ContextZero Overview](../zero/)*

### ContextCommerce (Platform)
The Product Information Management (PIM) and Harvester platform. Used for large-scale data ingestion, taxonomy classification, and semantic product matching.
*See: [ContextCommerce Overview](../commerce/)*

### ContextWorker (Hands)
The background execution engine built entirely on HashiCorp/Temporal infrastructure. It runs durable, retry-able, and long-running workflows (e.g., mass taxonomy classification jobs).
*See: [ContextWorker Overview](../worker/)*

### ContextView (Observability)
The central observability and admin dashboard. It provides a visual interface for managing tenants, viewing execution traces, configuring project schemas, and interacting with the system as a Human-in-the-Loop.
*See: [ContextView Overview](../view/)*


# ==========================================================================
# FILE: docs/website/src/content/docs/concepts/grpc.md
# ==========================================================================

---
title: gRPC Contracts
description: Protocol Buffer service definitions that bind the ContextUnity ecosystem.
---

All ContextUnity services communicate via **gRPC** — a high-performance RPC framework using Protocol Buffers for type-safe serialization. The `.proto` files are defined in [ContextCore](https://github.com/ContextUnity/contextcore) and compiled into stubs used by every service.

## Proto File Structure

```
cu/core/protos/
├── contextunit.proto   # ContextUnit message (shared by all)
├── brain.proto          # BrainService RPCs
├── router.proto         # RouterService RPCs
├── worker.proto         # WorkerService RPCs
├── shield.proto         # ShieldService RPCs
├── admin.proto          # AdminService RPCs (ContextView)
└── zero.proto           # ZeroService RPCs
```

## Key Design: Unified Envelope

All RPCs use `ContextUnit` as both input and output. Domain-specific data goes in the `payload` field:

```protobuf
rpc QueryMemory(contextcore.ContextUnit) returns (stream contextcore.ContextUnit);
```

This means every call carries provenance, security scopes, and tracing metadata automatically.

## Service Definitions

### BrainService

```protobuf
service BrainService {
    // Knowledge
    rpc Search(ContextUnit) returns (stream ContextUnit);
    rpc Upsert(ContextUnit) returns (ContextUnit);
    rpc QueryMemory(ContextUnit) returns (stream ContextUnit);
    rpc GraphSearch(ContextUnit) returns (ContextUnit);
    rpc CreateKGRelation(ContextUnit) returns (ContextUnit);

    // Memory
    rpc AddEpisode(ContextUnit) returns (ContextUnit);
    rpc GetRecentEpisodes(ContextUnit) returns (stream ContextUnit);
    rpc UpsertFact(ContextUnit) returns (ContextUnit);
    rpc GetUserFacts(ContextUnit) returns (stream ContextUnit);

    // News
    rpc UpsertNewsItem(ContextUnit) returns (ContextUnit);
    rpc GetNewsItems(ContextUnit) returns (stream ContextUnit);
    rpc UpsertNewsPost(ContextUnit) returns (ContextUnit);
    rpc CheckNewsPostExists(ContextUnit) returns (ContextUnit);

    // Traces
    rpc LogTrace(ContextUnit) returns (ContextUnit);
    rpc GetTraces(ContextUnit) returns (stream ContextUnit);

    // Taxonomy
    rpc UpsertTaxonomy(ContextUnit) returns (ContextUnit);
    rpc GetTaxonomy(ContextUnit) returns (stream ContextUnit);
}
```

### RouterService

```protobuf
service RouterService {
    rpc ExecuteAgent(ContextUnit) returns (ContextUnit);
    rpc StreamAgent(ContextUnit) returns (stream ContextUnit);
    rpc ExecuteDispatcher(ContextUnit) returns (ContextUnit);
    rpc StreamDispatcher(ContextUnit) returns (stream ContextUnit);
    rpc RegisterTools(ContextUnit) returns (ContextUnit);
    rpc DeregisterTools(ContextUnit) returns (ContextUnit);
    rpc ToolExecutorStream(stream ContextUnit) returns (stream ContextUnit);
}
```

### WorkerService

```protobuf
service WorkerService {
    rpc StartWorkflow(ContextUnit) returns (ContextUnit);
    rpc GetTaskStatus(ContextUnit) returns (ContextUnit);
    rpc ExecuteCode(ContextUnit) returns (ContextUnit);   // Planned (currently UNIMPLEMENTED)
}
```

### ShieldService

```protobuf
service ShieldService {
    // Core security
    rpc Scan(ContextUnit) returns (ContextUnit);
    rpc EvaluatePolicy(ContextUnit) returns (ContextUnit);
    rpc CheckCompliance(ContextUnit) returns (ContextUnit);
    rpc RecordAudit(ContextUnit) returns (ContextUnit);
    rpc MintToken(ContextUnit) returns (ContextUnit);
    rpc VerifyToken(ContextUnit) returns (ContextUnit);
    rpc RevokeToken(ContextUnit) returns (ContextUnit);
    rpc GetStats(ContextUnit) returns (ContextUnit);

    // Secrets management
    rpc GetSecret(ContextUnit) returns (ContextUnit);
    rpc PutSecret(ContextUnit) returns (ContextUnit);
    rpc ListSecrets(ContextUnit) returns (ContextUnit);
    rpc RotateSecret(ContextUnit) returns (ContextUnit);

    // Encryption
    rpc Encrypt(ContextUnit) returns (ContextUnit);
    rpc Decrypt(ContextUnit) returns (ContextUnit);
}
```

### ZeroService

```protobuf
service ZeroService {
    rpc Anonymize(ContextUnit) returns (ContextUnit);
    rpc Deanonymize(ContextUnit) returns (ContextUnit);
    rpc ScanPII(ContextUnit) returns (ContextUnit);
    rpc ProcessPrompt(ContextUnit) returns (ContextUnit);
    rpc DestroySession(ContextUnit) returns (ContextUnit);
    rpc GetStats(ContextUnit) returns (ContextUnit);
}
```

:::note[Commerce Operations]
`CommerceService` was decommissioned. Commerce matching operations (`MatchDuckDB`, `GetPendingVerifications`, `SubmitVerification`) are now handled as mixins on `BrainService`. Product CRUD operations live in the Commerce Django extension.
:::

### AdminService (ContextView)

```protobuf
service AdminService {
    // Health & Monitoring
    rpc GetServiceHealth(ContextUnit) returns (ContextUnit);
    rpc GetServiceMetrics(ContextUnit) returns (ContextUnit);
    rpc CheckServiceConnectivity(ContextUnit) returns (ContextUnit);

    // Memory
    rpc GetMemoryStats(ContextUnit) returns (ContextUnit);
    rpc GetMemoryLayerStats(ContextUnit) returns (ContextUnit);

    // Agent Management
    rpc ListAgents(ContextUnit) returns (ContextUnit);
    rpc GetAgentConfig(ContextUnit) returns (ContextUnit);
    rpc UpdateAgentPermissions(ContextUnit) returns (ContextUnit);
    rpc UpdateAgentTools(ContextUnit) returns (ContextUnit);
    rpc GetAgentActivity(ContextUnit) returns (ContextUnit);

    // Traces & Debugging
    rpc GetTraceDetails(ContextUnit) returns (ContextUnit);
    rpc SearchTraces(ContextUnit) returns (ContextUnit);
    rpc GetTraceChainOfThought(ContextUnit) returns (ContextUnit);

    // Analytics
    rpc GetSystemAnalytics(ContextUnit) returns (ContextUnit);
    rpc GetErrorAnalytics(ContextUnit) returns (ContextUnit);

    // Self-Healing
    rpc DetectSystemErrors(ContextUnit) returns (ContextUnit);
    rpc TriggerSelfHealing(ContextUnit) returns (ContextUnit);
    rpc GetHealingStatus(ContextUnit) returns (ContextUnit);
}
```

## Connecting to Services

```python
from contextunity.core import create_channel_sync
from contextunity.core import brain_pb2_grpc, router_pb2_grpc, worker_pb2_grpc

# Create channels
brain_channel = create_channel_sync("localhost:50051")
router_channel = create_channel_sync("localhost:50052")
worker_channel = create_channel_sync("localhost:50053")

# Create stubs
brain_stub = brain_pb2_grpc.BrainServiceStub(brain_channel)
router_stub = router_pb2_grpc.RouterServiceStub(router_channel)
worker_stub = worker_pb2_grpc.WorkerServiceStub(worker_channel)
```

## Compiling Protos

After editing any `.proto` file, regenerate Python stubs:

```bash
cd packages/core
./compile_protos.sh
```

:::caution[Proto Compatibility Rules]
- **Never** remove or renumber existing fields
- Add new fields as `optional` for backward compatibility
- After editing protos, all downstream services must update their stubs
:::

## Token Transmission

Authorization tokens are passed via gRPC metadata:

```python
metadata = [("authorization", f"Bearer {token_data}")]
response = stub.QueryMemory(request, metadata=metadata)
```

Every service has a `ServicePermissionInterceptor` that extracts, decrypts, and verifies the token's permissions before the RPC handler runs.


# ==========================================================================
# FILE: docs/website/src/content/docs/core/brain-client.md
# ==========================================================================

---
title: BrainClient SDK
description: High-level Python client for ContextBrain — search, memory, taxonomy, news, and commerce operations.
---

`BrainClient` is the recommended way to interact with ContextBrain from Python. It provides a typed, mixin-based API that works in both **gRPC mode** (production) and **local mode** (development).

## Quick Start

```python
from contextunity.core import BrainClient

# gRPC mode (connects to running Brain service)
client = BrainClient(host="localhost:50051")

# Search
results = await client.search(
    tenant_id="my_project",
    query_text="How does RAG work?",
    limit=5,
    source_types=["document", "article"],
)
for r in results:
    print(f"Score: {r.score}, Content: {r.content}")
```

## Mixin Architecture

BrainClient is composed of mixins, each providing a domain of operations:

![core-brainclient](../../../assets/diagrams/core-brainclient.svg)

## Knowledge Operations (Semantic Search)

The Knowledge Store is designed for Retrieval-Augmented Generation (RAG). It allows you to store documents, index them using vector embeddings (`pgvector`), and relate them using a semantic Knowledge Graph.

The `BrainClient` abstracts away the complex gRPC protobuf construction, allowing you to easily perform semantic search, upsert chunks, and traverse Knowledge Graph relations natively in Python.

```python
# Search
results = await client.search(
    tenant_id="my_project",
    query_text="How does PostgreSQL handle concurrency?",
    limit=10,
    source_types=["document"],
)

# Upsert
await client.upsert(
    tenant_id="my_project",
    content="PostgreSQL uses MVCC for concurrency...",
    source_type="document",
    metadata={"source": "docs", "page": 42},
    doc_id="doc_123",  # optional, for updates
)

# Knowledge Graph relation
await client.create_kg_relation(
    tenant_id="my_project",
    source_type="concept",
    source_id="PostgreSQL",
    relation="USES",
    target_type="concept",
    target_id="MVCC",
)

# Graph traversal
graph_result = await client.graph_search(
    tenant_id="my_project",
    entrypoint_ids=["PostgreSQL"],
    max_hops=2,
    allowed_relations=["USES", "REQUIRES"],
    max_results=200,
)
```

## Memory Operations (Tracking the User)

While the Knowledge Store holds static, tenant-level information (like product catalogs or company policies), the Memory Store is designed for dynamic, user-specific data.

It is split into two concepts:
1. **Episodic Memory**: A rolling transcript of past interactions/chats (Session history).
2. **User Facts**: Extracted, long-term traits about a specific user (e.g., "User prefers Ukrainian language", "User is allergic to peanuts").

```python
# Add episode
await client.add_episode(
    tenant_id="my_project",
    session_id="conv_abc123",
    role="user",
    content="What is RAG?",
)

# Get recent episodes
episodes = await client.get_recent_episodes(
    tenant_id="my_project",
    session_id="conv_abc123",
    limit=20,
)

# Upsert entity fact
await client.upsert_fact(
    tenant_id="my_project",
    entity_id="user_123",
    fact_type="preference",
    key="language",
    value="Ukrainian",
)

# Get user facts
facts = await client.get_user_facts(
    tenant_id="my_project",
    entity_id="user_123",
)
```

## Dual Mode

Every method supports both gRPC and local modes:

| Mode | When | How |
|------|------|-----|
| **gRPC** | Production, multi-service | `BrainClient(host="brain:50051")` |
| **Local** | Development, testing | `BrainClient(local_store=my_store)` |

In local mode, calls go directly to the storage layer without network overhead.


# ==========================================================================
# FILE: docs/website/src/content/docs/core/configuration.md
# ==========================================================================

---
title: Configuration
description: Config resolution architecture, precedence rules, and environment variables.
---

## Architecture

ContextUnity uses a **single config factory** (`load_service_config`) shared by all services and the CLI. The factory merges config files, `.env`, and environment variables with strict precedence rules.

### Precedence (highest wins)

```
ENV vars (shell)         ← always wins
└── .env file (CWD)     ← load_dotenv(override=False)
    └── service.yml      ← service-specific config
        └── contextunity.yml  ← platform defaults (CLI only)
            └── class defaults   ← Pydantic model
```

### Config File Resolution

When `load_service_config` looks for `{service}.yml`:

```
1. CU_{SERVICE}_CONFIG_FILE    ← explicit file path (highest)
2. CU_CONFIG_DIR/{service}.yml ← explicit directory
3. fallback_dirs/{service}.yml ← CWD for services, CLI dirs for CLI
4. /etc/contextunity/{service}.yml  ← Ansible production
```

`CU_CONFIG_DIR` overrides `fallback_dirs` when set. `.env` is always loaded from CWD regardless of config directory.

## Two Execution Contexts

### Service (standalone)

Services run independently from their own directory. Config is local:

```bash
# From services/brain/
uv run contextbrain serve
```

Resolution: `ENV > .env (CWD) > brain.yml (CWD) > /etc/contextunity/brain.yml > defaults`

The service has **no knowledge** of `contextunity.yml` — that file belongs exclusively to the CLI.

### CLI

The CLI reads `contextunity.yml` (platform config) via its own fallback chain:

```bash
contextunity up
contextunity brain status
```

Resolution for CLI config: `ENV > .env > contextunity.yml`

CLI helpers:
- `contextunity config init` creates a baseline `contextunity.yml` and `.env`
- `contextunity config init --yes` overwrites existing files non-interactively
- `contextunity config show` prints resolved config and external probe status (masked by default)
- `contextunity config show --show-secrets` reveals full security values for local debugging

CLI searches for `contextunity.yml` in:
1. `CU_CONFIG_DIR/` (if set)
2. `CWD/.contextunity/` → `~/.contextunity/` (fallback)
3. `/etc/contextunity/` (system)

Both contexts can run simultaneously without conflicts — they read different config sources.

### External Services from CLI Config

`contextunity.yml` may define optional external integrations:

```yaml
shield:
  enabled: false
  url: localhost:50054

zero:
  enabled: false
  url: localhost:50053
```

When configured, CLI forwards:
- `CU_SHIELD_GRPC_URL`
- `CU_ZERO_GRPC_URL`

to local Router/Brain/Worker runtime env, and prints startup/status reachability probes.

### CI / Production

Set `CU_CONFIG_DIR=/etc/contextunity` — both CLI and services find their configs in one place:
- CLI → `/etc/contextunity/contextunity.yml`
- Brain → `/etc/contextunity/brain.yml`
- Router → `/etc/contextunity/router.yml`

## SharedConfig

```python
from contextunity.core.config import get_core_config

config = get_core_config()
```

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `LOG_LEVEL` | `INFO` | Logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) |
| `LOG_JSON` | `false` | Use JSON log format |
| `REDIS_ENABLED` | `true` | Enable Redis for service mesh and caching |
| `REDIS_URL` | — | Redis connection URL (e.g., `redis://localhost:6379/0`) |
| `SERVICE_NAME` | — | Service name for observability |
| `SERVICE_VERSION` | — | Service version for observability |
| `CU_LOCAL_MODE` | `false` | Local mode — embedded SQLite, Huey task runner |
| `CU_BRAIN_MODE` | `grpc` | Brain mode: `grpc` (remote) or `local` (SQLite) |
| `CU_CONFIG_DIR` | CWD | Override config file search directory |

### Security Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `CU_PROJECT_SECRET` | — | HMAC secret for Open Source mode |
| `CU_SHIELD_GRPC_URL` | — | Shield gRPC endpoint for Enterprise mode |
| `REDIS_SECRET_KEY` | `false` | Encryption key for Redis-stored secrets |
| `SHIELD_MASTER_KEY` | — | Shield PKI master key |

:::tip[Backend Auto-Detection]
- `CU_PROJECT_SECRET` set → `HmacBackend` (Open Source, stdlib only)
- `CU_SHIELD_GRPC_URL` set → `SessionTokenBackend` (Enterprise, Shield-signed)
:::

### Config File Override Variables

| Variable | Scope | Description |
|----------|-------|-------------|
| `CU_CONFIG_DIR` | All | Directory for `{service}.yml` files. Overrides CWD and fallback dirs |
| `CU_BRAIN_CONFIG_FILE` | Brain | Explicit path to brain config file |
| `CU_ROUTER_CONFIG_FILE` | Router | Explicit path to router config file |
| `CU_CONTEXTUNITY_CONFIG_FILE` | CLI | Explicit path to `contextunity.yml` |
| `CU_{SERVICE}_CONFIG_FILE` | Any | Pattern: uppercase service name |

### Adding New Config Options

1. Add field to `SharedConfig` in `models.py`:
```python
class SharedConfig(BaseModel):
    my_new_option: str = Field(default="", description="My new option")
```

2. Add env mapping in `_shared_env_kwargs()` inside `factory.py`:
```python
"MY_NEW_OPTION": "my_new_option",
```

3. Document in this page
4. Add tests

## Systemd Credentials (Production)

In production, secrets can be provisioned via `systemd-creds` instead of `.env` files:

```python
from contextunity.core.config import _read_credential

secret = _read_credential("shield_master_key", os.getenv("SHIELD_MASTER_KEY", ""))
```

### Priority

```
systemd-creds → ENV vars → .env → defaults
```

:::tip[Managed Secrets]
The following secrets are automatically handled via `_read_credential()`:
- `shield_master_key` — Shield PKI encryption
- `shield_encryption_key` — Shield compliance store
- `cu_project_secret` — HMAC signing
- `redis_secret_key` — Redis encryption
- `django_secret_key` — View (Django) session key
:::


# ==========================================================================
# FILE: docs/website/src/content/docs/core/discovery.md
# ==========================================================================

---
title: Project Registry & Discovery
description: How ContextUnity tracks projects, enforces ownership, and degrades gracefully without Redis.
---

In a distributed service mesh, services need to know where other services live and who is allowed to execute specific tools. **ContextCore** provides a unified Redis-based registry for both Service Discovery and Project Ownership.

## The Big Picture: Project Ownership

When an external project (e.g., a medical portal or an online store) connects to ContextRouter to register its local tools (via `ToolExecutorStream`), how does the Router know that this connection is legitimate?

If we only rely on the `ContextToken`, we know the token is valid, but we don't know if the tenant possessing that token *actually owns the project* they are trying to bind to. Without an explicit registry, "Tenant B" could maliciously connect and claim to be "Project A", intercepting Project A's tool execution requests.

To solve this, ContextUnity uses the **Project Registry**.

### 1. Adding a Project

When a new project is provisioned (usually via the ContextView admin dashboard), it must be explicitly registered. This establishes a physical bond between the logical `project_id` and the cryptographic `tenant_id` that owns it.

```python
from contextunity.core import register_project

# Binds the "project_portal" project to the "tenant_project_ops" identity.
# It also declares exactly which external tools this project is allowed to host.
register_project(
    project_id="project_portal",
    owner_tenant="tenant_project_ops",
    tools=["search_records", "create_record"],
)
```

### 2. Service Verification (Anti-Spoofing)

When the project later connects to the Router using its `ContextToken`, the gRPC endpoints responsible for tool registration and bidirectional streaming immediately challenge the connection:

```python
from contextunity.core import verify_project_owner

# Inside the gRPC Handler:
# 1. We read the project_id from the incoming gRPC message.
# 2. We read the verified tenant_id from the interceptor's ContextToken.

is_owner = verify_project_owner(
    project_id=request.project_id,
    tenant_id=context_token.tenant_id
)

if not is_owner:
    raise SecurityError("Tenant spoofing detected: Token does not own this project.")
```

If the token belongs to `tenant_malicious`, the `verify_project_owner` function checks Redis, sees that `project_portal` belongs to `tenant_project_ops`, and immediately terminates the connection.

---

## Service Discovery

Beyond project ownership, the registry tracks the physical networking endpoints of running services.

When a service like `ContextBrain` boots, it starts a background heartbeat thread that registers its presence:

```python
from contextunity.core import register_service

# Announce presence to the mesh
register_service(
    service="brain",
    instance="pod-123",
    endpoint="brain-service.internal:50051",
    tenants=["project_a", "project_b"], # Optional: Sharding by tenant
    metadata={"version": "1.0"},
)
```

Other services can then dynamically discover it without hardcoded IP configurations:

```python
from contextunity.core import discover_endpoints

# Finds the gRPC address for the brain service handling 'project_a'
endpoints = discover_endpoints(service="brain", tenant_id="project_a")
# Returns: {"pod-123": "brain-service.internal:50051"}
```

---

## Redis Infrastructure & Graceful Fallback

Both the Project Registry and Service Discovery rely on Redis as their fast, centralized state store.

### Encryption in Transit (TLS)

The connection between ContextUnity services and Redis is configured globally via the `REDIS_URL` environment variable.

By default, developers often use `redis://` for local, unencrypted testing. However, ContextCore's Pydantic configuration (`SharedConfig`) explicitly validates and supports **TLS Encrypted connections**.

For production (especially in multi-cloud or cross-VPC setups), you MUST use the `rediss://` scheme:

```bash
# Secure, TLS-encrypted connection to Managed Redis (e.g. AWS ElastiCache / MemoryDB)
export REDIS_URL="rediss://default:password@my-redis-host:6379/0"
```

When `rediss://` is provided, the underlying `redis-py` asynchronously establishes a secure TLS connection, ensuring that all Project Registry heartbeats and token bindings are encrypted in transit.

---

### What if Redis is not installed? (Fail-Open for Dev)

ContextUnity is explicitly designed for a painless local development experience. The `redis` Python package is an *optional* dependency in `contextunity.core`, and a running Redis server is not mandatory for the system to boot.

If ContextCore attempts to register a project or verify an owner, and `redis` is missing (or fails to connect), the system **degrades gracefully**:

1. **Logs a Warning**: The system prints a debug/warning log:
   > *"Project registry: redis not installed — ownership enforcement DISABLED for 'project_portal'. Install redis to enable project hijack protection."*
2. **Fails Open**: `verify_project_owner()` will automatically return `True`.

**Why Fail-Open?**
When you are running a single script locally or prototyping a new agent, you shouldn't need to spin up a Dockerized Redis instance just to test your code.

**Production Requirement:**
In production deployments, you MUST install the `redis` package and define `REDIS_URL`. ContextView health-checks will fail if the registry is unreachable in production environments, ensuring that project hijack protection is strictly enforced.


# ==========================================================================
# FILE: docs/website/src/content/docs/core/grpc-contracts.md
# ==========================================================================

---
title: gRPC Contracts
description: Protocol Buffer definitions, ContextUnit envelope pattern, and proto compilation.
---

All ContextUnity services communicate via gRPC using a universal **ContextUnit envelope** — every RPC accepts and returns `contextunity.core.ContextUnit`. Domain-specific data flows through the `payload` dict.

## ContextUnit Envelope Pattern

```protobuf
// Every service uses ContextUnit as input and output
rpc Search(contextunity.core.ContextUnit) returns (stream contextunity.core.ContextUnit);
rpc Upsert(contextunity.core.ContextUnit) returns (contextunity.core.ContextUnit);
```

This pattern unifies security (token travels with every call), provenance tracking, and error handling across the entire mesh.

## Proto Definitions

All proto files live in `packages/core/protos/`:

### brain.proto — 17 RPCs

```protobuf
service BrainService {
    // Knowledge
    rpc Search(ContextUnit) returns (stream ContextUnit);
    rpc GraphSearch(ContextUnit) returns (ContextUnit);
    rpc CreateKGRelation(ContextUnit) returns (ContextUnit);
    rpc Upsert(ContextUnit) returns (ContextUnit);
    // Memory
    rpc QueryMemory(ContextUnit) returns (stream ContextUnit);
    rpc AddEpisode(ContextUnit) returns (ContextUnit);
    rpc GetRecentEpisodes(ContextUnit) returns (stream ContextUnit);
    rpc UpsertFact(ContextUnit) returns (ContextUnit);
    rpc GetUserFacts(ContextUnit) returns (stream ContextUnit);
    // News
    rpc UpsertNewsItem(ContextUnit) returns (ContextUnit);
    rpc GetNewsItems(ContextUnit) returns (stream ContextUnit);
    rpc UpsertNewsPost(ContextUnit) returns (ContextUnit);
    rpc CheckNewsPostExists(ContextUnit) returns (ContextUnit);
    // Traces
    rpc LogTrace(ContextUnit) returns (ContextUnit);
    rpc GetTraces(ContextUnit) returns (stream ContextUnit);
    // Taxonomy
    rpc UpsertTaxonomy(ContextUnit) returns (ContextUnit);
    rpc GetTaxonomy(ContextUnit) returns (stream ContextUnit);
}
```

:::note[Commerce Operations]
`CommerceService` was decommissioned. Commerce matching operations (`MatchDuckDB`, `GetPendingVerifications`, `SubmitVerification`) are now handled as mixins on `BrainService`. Product CRUD operations live in the Commerce Django extension (Oscar/Wagtail).
:::

### worker.proto — 3 RPCs

```protobuf
service WorkerService {
    rpc StartWorkflow(ContextUnit) returns (ContextUnit);
    rpc GetTaskStatus(ContextUnit) returns (ContextUnit);
    rpc ExecuteCode(ContextUnit) returns (ContextUnit);
}
```

### Additional Services

| Proto | Service | Purpose |
|-------|---------|---------|
| `router.proto` | RouterService | Dispatch, invoke graph, plugin management |
| `admin.proto` | AdminService | Agent management, traces, memory, health (contextunity.view) |
| `shield.proto` | ShieldService | Firewall scan, token validation, policy management |
| `zero.proto` | ZeroService | PII anonymization, deanonymization, session management |
| `contextunit.proto` | — | Base ContextUnit message definition |

## Proto Compilation

After modifying any `.proto` file, regenerate stubs immediately:

```bash
uv run python scripts/build_protos.py
```

This generates `*_pb2.py` and `*_pb2_grpc.py` files for all 8 protos.

:::caution[Proto Rules]
- **Append only** — never delete or renumber existing proto fields
- **Never edit generated files** — `*_pb2.py` are auto-generated
- **Import from core** — `from contextunity.core import brain_pb2`, never local copies
- Git hooks and Ansible pre-flight block commits/deploys with untracked proto changes
:::

## Importing Stubs

```python
# Correct — always import from contextunity.core
from contextunity.core import brain_pb2, brain_pb2_grpc
from contextunity.core import contextunit_pb2

# Create client
channel = grpc.aio.insecure_channel("localhost:50051")
stub = brain_pb2_grpc.BrainServiceStub(channel)

# All RPCs use ContextUnit
unit = ContextUnit(payload={"tenant_id": "my_app", "query": "..."})
response = await stub.Upsert(unit.to_protobuf(contextunit_pb2))
```


# ==========================================================================
# FILE: docs/website/src/content/docs/core/permissions.md
# ==========================================================================

---
title: Permissions & Access Control
description: Permission constants, tool policies, namespace profiles, and access enforcement.
---

ContextCore provides a comprehensive permission system for controlling access to tools, graphs, and service operations. This system acts as the Application-Level Authorization layer within the [ContextUnity Security Scope](./security-scope/).

## Permission Format

Permissions follow `domain:action` or `domain:action:resource` patterns:

```python
from contextunity.core import Permissions

# Constants for common permissions
Permissions.BRAIN_READ     # "brain:read"
Permissions.BRAIN_WRITE    # "brain:write"
Permissions.TOOL_ALL       # "tool:*"
Permissions.ADMIN_ALL      # "admin:all"
```

## Access Check Helpers

These helper methods are primarily used inside Python orchestrator tools and `gRPC Interceptors` to validate whether a calling tenant has the right to invoke a specific action.

### Tool Access

```python
from contextunity.core import has_tool_access, has_tool_scope_access, check_tool_scope

# Basic tool access check
has_tool_access(token.permissions, "brain_search")   # True/False

# Scoped access (read, write, admin)
from contextunity.core import ToolScope
has_tool_scope_access(token.permissions, "sql", ToolScope.ADMIN)  # True/False
```

### Graph Access

```python
from contextunity.core import has_graph_access

# Check if token can execute a specific graph
has_graph_access(token.permissions, "rag_retrieval")     # True/False
has_graph_access(token.permissions, "commerce_search")   # True/False
```

### Registration Access

```python
from contextunity.core import has_registration_access

# Check if token can register tools for a project
has_registration_access(token.permissions, "my_project")  # True/False
```

## Tool Policies

Tool policies classify operations by **risk level** and control enforcement:

```python
from contextunity.core import ToolPolicy, ToolRisk, ToolScope

# Risk levels
ToolRisk.LOW       # Read-only operations
ToolRisk.MEDIUM    # Data modification
ToolRisk.HIGH      # System-level operations
ToolRisk.CRITICAL  # Destructive/irreversible

# Scopes
ToolScope.READ     # Read-only access
ToolScope.WRITE    # Write access
ToolScope.ADMIN    # Administrative access
```

### check_tool_scope

The main authorization + policy enforcement function:

```python
from contextunity.core import check_tool_scope

# Returns: "allow", "hitl" (human-in-the-loop), or "deny"
result = check_tool_scope(
    permissions=token.permissions,
    tool_name="sql",
    scope=ToolScope.ADMIN,
    policy=my_tool_policy,    # optional ToolPolicy override
)

if result == "deny":
    raise PermissionError("Access denied")
elif result == "hitl":
    # Request human approval before proceeding
    await request_approval()
```

## User Namespaces

Namespace profiles define permission tiers:

```python
from contextunity.core import UserNamespace, NAMESPACE_PROFILES

# Access tiers
UserNamespace.FREE     # Basic access
UserNamespace.PRO      # Extended access
UserNamespace.ADMIN    # Full tenant admin
UserNamespace.SYSTEM   # System-level (internal)
```

`NAMESPACE_PROFILES` maps each namespace to a set of default permissions.

## Permission Inheritance

```python
from contextunity.core import PERMISSION_INHERITANCE, expand_permissions

# Permissions implicitly include child permissions
# e.g., "graph:dispatcher" implies access to all sub-graphs
expanded = expand_permissions(token.permissions)
```

`PERMISSION_INHERITANCE` defines which permissions inherit from others. For example, `graph:dispatcher` implies `graph:rag_retrieval`, `graph:gardener`, etc.

## Project Profiles

```python
from contextunity.core import PROJECT_PROFILES

# Pre-defined permission sets for common project types
# Used during project registration to assign default permissions
```


# ==========================================================================
# FILE: docs/website/src/content/docs/core/sdk.md
# ==========================================================================

---
title: Core SDK Reference
description: Python API reference for contextunity.core's public modules.
---

## ContextUnit

The [ContextUnit](../concepts/glossary/#contextunit) is the atomic unit of data exchange across the entire ContextUnity mesh. Instead of passing fragmented strings or dicts between services, every request and response is wrapped in a `ContextUnit`.

This ensures that metadata (like `provenance` tracing) travels alongside the `payload`, enabling full observability.

```python
from contextunity.core import ContextUnit

unit = ContextUnit(
    payload={"key": "value"},
    provenance=["service:action"],
)

# Serialize to protobuf
proto = unit.to_protobuf(pb2_module)

# Deserialize from protobuf
unit = ContextUnit.from_protobuf(proto)

# JSON serialization
json_data = unit.model_dump()
```

## ContextToken & TokenBuilder

The [ContextToken](../concepts/glossary/#contexttoken) provides stateless authentication. Rather than hitting a database to check if a request is authorized, the `TokenBuilder` cryptographically signs the token.

- **Minting**: Creates a root token for a tenant with specific permissions.
- **Validation**: Ensures the token is mathematically valid, not expired, and has the required permission (used extensively by the `SecurityGuard`).
- **Attenuation**: Allows a service to create a "lesser" token (delegation) for a background worker, restricting its permissions to only what is strictly necessary.

```python
from contextunity.core.tokens import ContextToken, TokenBuilder

# Create a builder
builder = TokenBuilder(enabled=True)

# Mint a root token
token = builder.mint_root(
    user_ctx={},
    permissions=["brain:read", "brain:write"],
    ttl_s=3600,
    allowed_tenants=["my_project"],
    user_id="user_123",
)

# Validate
token.has_permission("brain:read")    # True
token.can_access_tenant("my_project") # True
token.is_expired()                    # False

# Attenuate (delegate with fewer permissions)
child = builder.attenuate(
    token,
    permissions=["brain:read"],  # Subset only
    agent_id="sub-agent",
)

# Verify (raises PermissionError if invalid)
builder.verify(token, required_permission="brain:read")
```

## SharedConfig

To prevent "hidden" environmental variables spread across the codebase, contextunity.core enforces centralized configuration via Pydantic. By using `SharedConfig`, all loaded environment variables are strictly typed and validated at startup.

If a required variable is missing or malformed, the application fails fast during boot rather than crashing later in production.

```python
from contextunity.core.config import get_core_config

# Load from environment variables + YAML config
config = get_core_config()

# Access validated settings
print(config.log_level)       # LogLevel.INFO
print(config.redis.url)       # "redis://localhost:6379/0"
print(config.redis.enabled)   # True
```

:::note
Never use `os.environ.get()` directly. Use `get_core_config()` or extend `SharedConfig` — it provides validation, YAML overlay, and type safety.
:::

## Logging

All ContextUnity services must use structured, unified logging. The `get_contextunit_logger` ensures logs are formatted correctly for DataDog or ELK stacks.

More importantly, it forces the use of `safe_log_value()` to prevent accidental leakage of API Keys, LLM Provider tokens, or PII into the observability stack.

```python
from contextunity.core.logging import get_contextunit_logger, safe_log_value

logger = get_contextunit_logger(__name__)

# Safe logging of sensitive values
logger.info("API Key: %s", safe_log_value(api_key))
```

The `safe_log_value()` helper automatically masks API keys, tokens, and passwords in log output.

## gRPC Utilities

```python
from contextunity.core.grpc_utils import create_channel_sync

# Create a gRPC channel with standard configuration
channel = create_channel_sync("localhost:50051")

# Use with service stubs
from contextunity.core import brain_pb2_grpc
stub = brain_pb2_grpc.BrainServiceStub(channel)
```

## Exception Types

```python
from contextunity.core.exceptions import (
    ContextUnityError,          # Base exception for all ContextUnity errors
    ConfigurationError,         # Invalid configuration
    SecurityError,              # Security/auth failures
    RetrievalError,             # Knowledge retrieval failures
    ProviderError,              # LLM/storage provider failures
    ConnectorError,             # Data source connector failures
    ModelError,                 # LLM model errors
    TransformerError,           # Data transformer failures
    IngestionError,             # Data ingestion failures
    StorageError,               # Storage backend failures
    DatabaseConnectionError,    # Database connection failures
    GraphBuilderError,          # Graph construction failures
    IntentDetectionError,       # Intent classification failures
)
```


# ==========================================================================
# FILE: docs/website/src/content/docs/core/security.md
# ==========================================================================

---
title: Security Integration
description: ContextUnity Security Model, Token Validation, Dual-Model Signing (HMAC vs Shield), and Service Discovery.
---

## Dual-Model Security Architecture

ContextUnity enforces a strict **"Token as Single Point of Truth (SPOT)"** security model based on **Per-Project Signing & Token Isolation**.

There are two operation modes, automatically detected at startup:

### 1. Open Source Mode (HMAC Keystream)
Used when deploying independent projects without the centralized Enterprise Shield.
- **Config:** `CU_PROJECT_SECRET` (unique per project).
- **Backend:** `HmacBackend` (stdlib HMAC-SHA256).
- **Flow:** The project's ContextUnity SDK hashes its manifest against `CU_PROJECT_SECRET` to mint an ephemeral registration token. The Router verifies this using its own `CU_PROJECT_SECRET` mapping from Redis. 

### 2. Enterprise Mode (Shield Session Tokens)
Used in large, multi-tenant deployments managed by contextunity.shield.
- **Config:** `CU_SHIELD_GRPC_URL` is set.
- **Backend:** `SessionTokenBackend` (Ed25519).
- **Flow:** Projects establish a zero-trust binding to Shield. A project's tools and permissions are registered **out-of-band** by an Infrastructure Operator using the Admin CLI (`uv run python -m contextunity.core.cli.admin sync-policy manifest.yaml`). At runtime, Shield issues a **short-lived Session Token** signed with its private Ed25519 node key. All services verify the token instantly using Shield's public key, without database lookups. Permissions are strictly controlled by the Shield Policy Engine, not self-declared by the project.

There is no `UnsignedBackend` or `SECURITY_ENFORCEMENT` toggle. **Security is always enforced.**

## Universal Capability Stripping (Manifest-Driven ABAC)

ContextUnity implements zero-trust execution boundaries at the node level via **Universal Capability Stripping**. When a LangGraph node or tool is executed by contextunity.router:

1. **Manifest Parsing:** The router reads the node's declarative `contextunity.project.yaml` definition.
2. **Scope Derivation:** It calculates the absolute minimum permissions needed (e.g., `shield:secrets:read:<tenant>/api_keys/MY_MODEL_KEY`, `zero:anonymize`, `tool:my_tool`).
3. **Token Attenuation:** The router invokes `TokenBuilder().attenuate()` right before calling the node's function, stripping all other privileges from the in-memory ContextToken and appending the node's name (`>node:model_executor`) to the cryptographically signed `provenance` chain.

This guarantees that even if an execution node is compromised via prompt injection, it **cannot read other project secrets via contextunity.shield** or execute unauthorized tools, enforcing a true Least-Privilege Architecture inside the router.

### Derived Permissions

Under the Manifest-First architecture, permissions are **Derived Permissions**. 
If a project's `contextunity.project.yaml` declares that it uses a specific LLM and a specific federated tool, the SDK's `ProjectBootstrapConfig` and the Router's registration compilation automatically compute the required permission scopes and grant them to the `ContextToken`. You do not need to manually configure or document these low-level string grants unless you are developing a new core platform service.
## Token Handling & Interceptors

### Server-side: SecurityGuard + ServicePermissionInterceptor

Each service constructs its own `ServicePermissionInterceptor` with a service-specific `RPC_PERMISSION_MAP`. See `contextunity.router.service.interceptors` or `contextunity.brain.service.interceptors` for examples.

```python
import grpc
from contextunity.core import (
    ServicePermissionInterceptor,   # Server-side: checks per-RPC permissions
    get_security_guard,             # Token validation, Shield firewall
    TokenMetadataInterceptor,       # Client-side: injects token into metadata
)

# In handler: validate token and Shield checks
guard = get_security_guard()
async def MyMethod(self, request, context):
    token = guard.validate_token(context)
    result = await guard.check_input(user_input)
    if result.blocked:
        context.abort(grpc.StatusCode.PERMISSION_DENIED, result.reason)
```

### Client-side: TokenMetadataInterceptor

```python
from contextunity.core import TokenMetadataInterceptor

interceptor = TokenMetadataInterceptor(token)
channel = grpc.aio.insecure_channel("brain:50051", interceptors=[interceptor])
```

## Auth Backends

The SDK uses `AuthBackend` for token attachment. Verification happens service-side.

```python
from contextunity.core import (
    AuthBackend,         # Protocol
    HmacBackend,         # Open Source: HMAC-SHA256
    SessionTokenBackend, # Enterprise: Ed25519 signed by Shield
    get_signing_backend,
    set_signing_backend,
)

# Backend is set at bootstrap (bootstrap_django / bootstrap_standalone)
backend = get_signing_backend()
metadata = backend.create_grpc_metadata(token)  # For gRPC calls
```

| Backend | Mode | Config Trigger |
|---------|------|----------------|
| `HmacBackend` | Open Source | Shield disabled + `CU_PROJECT_SECRET` |
| `SessionTokenBackend` | Enterprise | `services.shield.enabled` in manifest + `CU_SHIELD_GRPC_URL` |

## Redis Integrity Protection (Encrypt-then-MAC)

ContextUnity uses a centralized Redis registry (`discovery.py`) so all services can verify incoming gRPC requests. For Open Source projects, this registry stores their HMAC `project_secret`. Because Redis might be hosted externally, these secrets are never stored in plaintext.

Required Configuration for **all** ContextUnity platform services (Router, Brain, Worker, View, etc.):
```bash
REDIS_SECRET_KEY=yoursecret32bytes...
```

When `REDIS_SECRET_KEY` is configured:
1. The **Router** (during registration) uses **Encrypt-then-MAC** (HMAC counter-mode keystream + SHA256 MAC) to encrypt HMAC strings before saving them. 
2. **All other services** (Brain, Worker, etc.) use this exact same `REDIS_SECRET_KEY` to decrypt the HMAC secret when they intercept an incoming gRPC request, allowing them to verify the token signature.

> **Note on Enterprise Shield mode**: For projects using contextunity.shield, the Router asks Shield for the `public_key` (Ed25519) and stores it in Redis in plaintext JSON. Because these are public keys, the `_decrypt` function safely bypasses them. However, `REDIS_SECRET_KEY` must still be configured identically across the entire service cluster so that the platform can simultaneously support both Enterprise and HMAC projects in a Hybrid mode. For local development, set `REDIS_SECRET_KEY=false`.

## Migrating from Open-Source (HMAC) to Enterprise (Shield)

To upgrade a project to the contextunity.shield zero-trust architecture:

1. Deploy the contextunity.shield service and point `CU_SHIELD_GRPC_URL` in the Router/Brain/Worker templates to it.
2. Create the project in Shield. This generates the Ed25519 keypair and an admin token:
   ```bash
   contextshield project-create my-project \
     --permissions "brain:read,brain:write,router:execute"
   # Output includes admin_token — save it to Ansible vault
   ```
3. Use the admin token to manage project permissions remotely (no `SHIELD_MASTER_KEY` needed):
   ```bash
   contextshield project-policy my-project \
     --admin-token "shield-admin:my-project:Token..." \
     --permissions "brain:read,brain:write,router:execute"
   ```
4. Set `CU_SHIELD_GRPC_URL` in the project's own `.env`.
   
As soon as the SDK detects `CU_SHIELD_GRPC_URL`, it will automatically switch to the `SessionTokenBackend` handshake flow.

## Service Discovery & Project Registry

To prevent tenant spoofing ("Tenant B claiming to be Project A's owner"), ContextUnity uses a centralized Redis registry.

1. **Service Verification (Anti-Spoofing)**: Enforces that the incoming `ContextToken.tenant_id` legally owns the `project_id`.
2. **Service Discovery**: Allows gRPC nodes to find each other dynamically without hardcoded IPs.

For the full implementation guide, fallback mechanisms, and Redis configuration, see [Project Registry & Discovery](./discovery/).

## gRPC TLS

```python
from contextunity.core.grpc_utils import create_channel_sync, create_channel

# TLS is automatically enabled if GRPC_TLS_ENABLED=true or the URL starts with grpcs://
channel = create_channel_sync("brain.local:50051")
```


# ==========================================================================
# FILE: docs/website/src/content/docs/core/security-scope.md
# ==========================================================================

---
title: ContextUnity Security Scope
description: Symmetric vs. Asymmetric approaches to token signing, TLS transport security, and application secrets management.
---

ContextUnity uses stateless cryptographic tokens (`ContextToken`) to handle multi-tenancy and authentication without the need for central database lookups. The ecosystem supports two distinct signing approaches, balancing simplicity for internal networks against strict zero-trust security for enterprise deployments.

## 1. Open Source — Per-Project HMAC Signing

When all services belong to one organization and projects connect to a shared Router, the simplest approach is per-project HMAC signing.

This model is built-in to the open-source `contextunity.core` package and requires **no third-party dependencies** (stdlib only).

### How It Works

1. **Project Secret**: Each project generates its own `CU_PROJECT_SECRET` using the built-in CLI: `python -m contextunity.core.cli.mint hmac`.
2. **Bootstrap**: On startup, `contextunity.core.sdk.bootstrap.bootstrap_django()` (or `bootstrap_standalone()`) auto-detects `CU_PROJECT_SECRET` in the environment and creates an `HmacBackend`. It then calls `set_signing_backend(backend)` to cache it as a singleton.
3. **Registration**: The project sends a `RegisterManifest` gRPC to the Router **without** embedding `project_secret` in the bundle. Project signing material is resolved from secure runtime configuration (`CU_PROJECT_SECRET`) and discovery/Shield state.
4. **Signing**: For all subsequent calls, the project creates a `ContextToken` with a composite `kid` (e.g., `myproject:hmac-v1`) and signs it with its own HMAC secret.
5. **Verification**: The Router's `ServicePermissionInterceptor` parses the composite `kid`, fetches the project's encrypted secret from Redis via `get_project_key()`, builds an `HmacBackend`, and verifies the signature.

### Per-Project Isolation

Each project has its **own unique secret**. A compromised project cannot forge tokens for other projects — the Router verifies each token against the project's individually stored secret.

---

## 2. Enterprise — contextunity.shield (Asymmetric Ed25519 + Session Tokens)

For enterprise scenarios where multiple distinct organizations, third parties, or isolated microservices connect to one unified Brain & Router, the per-project HMAC model can be upgraded to asymmetric signing via **contextunity.shield**.

contextunity.shield provides a centralized security authority that guarantees a compromised project can never forge tokens for other tenants.

### How It Works

1. **Shield as Authority**: contextunity.shield maintains a per-project Ed25519 key pair database. Projects authenticate to Shield using their `CU_PROJECT_SECRET` (project identity verification).
2. **Session Tokens**: On bootstrap, when `CU_SHIELD_GRPC_URL` is set, the SDK creates a `SessionTokenBackend` instead of `HmacBackend`. This backend requests a session token from Shield, which is Ed25519-signed by Shield's private key.
3. **Registration**: The project sends `RegisterManifest` to the Router **without** a `project_secret` in the bundle. Instead, the Router fetches the project's Ed25519 public key from Shield via `GetProjectPublicKey()`.
4. **Verification**: The Router verifies tokens using the project's public key (cached in Redis). Key rotation is handled automatically — when a kid mismatch is detected, the Router re-fetches from Shield.

### The Trust Model (Zero-Trust)

Because the project never possesses the signing key (Shield signs on its behalf), even a total compromise of the project process won't leak the signing key. The Router can additionally enforce Shield policies (rate limits, permission boundaries) per project.

---

## 3. Transport Security (gRPC TLS)

Cryptographic token signing guarantees authenticity, but the data itself must be protected while traveling over the network. ContextUnity services communicate primarily via high-performance gRPC, which mandates encryption.

### Standard TLS

By default, when `GRPC_TLS_ENABLED=true`, ContextUnity services enforce TLS server verification.
- The server initializes using `GRPC_TLS_SERVER_CERT` and `GRPC_TLS_SERVER_KEY`.
- The client connects using `GRPC_TLS_CA_CERT` to verify it's talking to the legitimate Router/Brain.
- The client does *not* prove its identity at the TCP level; its identity is proven strictly via the `ContextToken` interceptors.

This standard model protects against Man-in-the-Middle (MitM) attacks.

### Mutual TLS (mTLS) — Zero-Trust (contextunity.shield)

For strict Zero-Trust deployments (like HIPAA compliance), **contextunity.shield** provides helpers for Mutual TLS (mTLS). In this mode, the client is additionally required to present a physical X.509 certificate to establish the TCP connection.

mTLS is enabled automatically when the client presents:
- `GRPC_TLS_CLIENT_CERT`
- `GRPC_TLS_CLIENT_KEY`

When both sides require mTLS, the Router refuses connection handshakes from any worker or client that lacks a valid certificate signed by the internal CA. Even if an attacker steals a perfectly valid, correctly signed `ContextToken`, their network request is dropped before it reaches the application layer, adding a powerful layer of defense-in-depth networking.

---

## 4. Application Secrets & Vault (contextunity.shield)

Beyond tokens and network encryption, applications (like Python agents in contextunity.router) frequently need API keys, database credentials, or third-party service tokens to perform their tasks.

Rather than injecting sensitive plaintext passwords directly into agents, **contextunity.shield** provides a dedicated gRPC Secrets API acting as a central Vault.

### Access Control

To interact with the Secrets API, a service must present a `ContextToken` carrying specific permissions:
- `shield:secrets:read` — required to read (`GetSecret`, `ListSecrets`, `Decrypt`)
- `shield:secrets:write` — required to modify (`PutSecret`, `RotateSecret`)

Because tokens are securely signed (via KmsBackend or HmacBackend) and strictly scoped to a `tenant_id`, the Secrets API guarantees that **Tenant A can never read Tenant B's API keys**.

### Manifest vs. runtime access

Bootstrap may **resolve** env vars listed under `manifest.secrets`, under `router.policy.langfuse` (`public_key_ref`, `secret_key_ref`, `host_ref`), and under LLM nodes (`model_secret_ref`) — and **sync** those values into Shield when enabled. **Storing a value in Shield is not authorization to use it.** Runtime reads still require a `ContextToken` whose permissions are **attenuated** to the paths the Router grants for that project (for example `shield:secrets:read:<tenant>/api_keys/<suffix>` derived from the registered manifest). Unreferenced paths are not readable even if they exist in the vault. Declare Langfuse only as nested `router.policy.langfuse` in the manifest — there is no separate legacy `langfuse_tracing_enabled` field on `policy`.

### Router gRPC authentication modes

Router accepts `authorization: Bearer <ContextToken>`.

- **OpenSource mode**: the project sends an HMAC-signed `ContextToken` directly to Router.
- **Enterprise Shield mode**: the project uses HMAC only to bootstrap/exchange with Shield; Shield issues an Ed25519-signed `ContextToken` carrying the required claims and permissions, and the project sends that token to Router.

### How Shield Manages Secrets

contextunity.shield abstracts the physical storage of secrets through different backends:
1. **EnvSecretStore** (Open-Source Default): Secrets are loaded securely into memory from environmental variables (e.g., `SHIELD_SECRET_OPENAI_KEY`). Good for basic setups.
2. **PgSecretStore** / **VaultSecretStore** (Enterprise): Real-time, encrypted-at-rest vault solutions leveraging PostgreSQL or HashiCorp Vault.

### Agent Workflow (Example)

When a contextunity.router Agent needs to call OpenAI:
1. The Agent does *not* contain `sk-proj-...` in its code.
2. Instead, the Agent makes a gRPC call to `contextunity.shield` asking for `openai_api_key`.
3. Shield verifies the agent's `ContextToken`, checks its `tenant_id`, and authenticates the read permission.
4. Shield retrieves the secret from its active backend (e.g., HashiCorp Vault) and returns it over the **mTLS encrypted channel**.
5. The Agent uses the key securely in memory and discards it after the execution cycle.

This ensures credentials remain centrally rotated, audited, and tightly segregated per project tenant.

---

## 5. Database-Level Isolation (PostgreSQL RLS)

Even if an attacker bypasses the Application Layer or a developer writes a vulnerable SQL tool (SQL Injection / Prompt Injection), ContextUnity enforces a final "Fail-Closed" layer of defense inside the database kernel.

**contextunity.brain** and **contextunity.commerce** utilize PostgreSQL **Row-Level Security (RLS)** to enforce strict Role-Based Access Control (RBAC) across two dimensions.

### Dual-Dimensional RLS Policies

When a gRPC handler connects to the PostgreSQL pool, it passes the verified `ContextToken`. The database connection wrapper performs the following before executing any application query:

```sql
-- Inject token values into the physical DB session
SET LOCAL app.current_tenant = '{tenant_id}';
SET LOCAL app.current_user = '{user_id}';
```

All tables containing personal or project data (e.g., `knowledge_nodes`, `episodic_events`, `user_facts`) carry hardened RLS policies:

1. **Tenant Isolation (B2B):**
   ```sql
   USING (tenant_id = current_setting('app.current_tenant', true))
   ```
   *Guarantees that Project A can never SELECT or UPDATE rows belonging to Project B.*

2. **User Isolation (B2C):**
   ```sql
   USING (... AND (user_id IS NULL OR user_id = current_setting('app.current_user', true)))
   ```
   *Guarantees that inside the same Tenant, User A can never see User B's episodic memory or personal RAG vectors.*

### Role Enforcement

The application itself connects using the `brain_app` PostgreSQL role. This role does **not** have the `BYPASSRLS` privilege, meaning the PostgreSQL kernel rigidly enforces these policies on every query. The `brain_admin` role (used exclusively by the backend dashboard) is the only role capable of viewing cross-tenant metrics.


# ==========================================================================
# FILE: docs/website/src/content/docs/infra/deployment.md
# ==========================================================================

---
title: Deployment Principles
description: How ContextUnity services scale, deploy, and configure across dev and production.
---

ContextUnity is fully containerized and designed originally as a distributed service mesh over gRPC. It degrades gracefully into monolithic or single-script contexts for development.

## 1. Environments

### Local Development
In local mode, the goal is minimal friction.
* **Orchestration**: `docker-compose.yml`
* **Network**: All containers run on a single `contextunity-net` bridge. Services talk to each other via internal DNS (`brain:50051`, `router:50052`).
* **Storage**: A single PostgreSQL container handles both `contextunity.brain` and `contextunity.commerce` schemas. Redis is optional. Local volume mounts are used for persistent data.
* **Security**: Security is always on. Each project uses its own `CU_PROJECT_SECRET` (per-project HMAC). Redis encryption is disabled (`REDIS_SECRET_KEY=false`). TLS is disabled (`GRPC_TLS_ENABLED=false`). Secrets are read from plain `.env` files.

### Production Deployment
Production environments focus on Zero-Trust, high availability, and horizontal scaling.
* **Orchestration**: Ansible playbooks (`infrastructure/ansible/`) targeting physical/virtual Linux hosts, OR Kubernetes (Helm).
* **Network**: Services communicate primarily over standard gRPC, bound to discrete ports.
* **Storage**: High-availability external managed databases (e.g., AWS RDS, ElastiCache).
* **Security**: Security is always on. Per-project HMAC (`CU_PROJECT_SECRET`) or Enterprise Shield (`CU_SHIELD_GRPC_URL`). Redis secrets encrypted (`REDIS_SECRET_KEY`). gRPC connections enforce TLS (`GRPC_TLS_ENABLED=true`) or mTLS if required.

## 2. Horizontal Scaling

Every Python service (`contextunity.router`, `contextunity.brain`, `contextunity.worker`) is designed to be **stateless**.

### The Flow of Scaling
1. **Spin Up**: A new container of `contextunity.brain` starts up.
2. **Heartbeat**: Upon startup, the service registers itself to the central Redis Service Discovery registry (ex: `brain-replica-2:50051`).
3. **Routing**: `contextunity.router` periodically checks the Redis registry. It discovers `brain-replica-2` and adds it to its internal gRPC load-balancing pool.
4. **Execution**: Traffic is load-balanced (Round-Robin or by `tenant_id` sharding) across all running replicas.

You can safely scale any tier up or down (e.g., run 10x `contextunity.worker` pods during a massive Harvester product ingestion) without notifying the rest of the cluster — the Redis registry handles the discovery automatically.

## 3. Configuration Management

ContextUnity rejects global state and scattered `os.getenv()` calls. All configuration is strictly managed through Pydantic `SharedConfig`.

### The Rule of Settings
1. **Centralized**: All base infrastructure settings (`REDIS_URL`, `LOG_LEVEL`, `OTEL_ENABLED`) are defined in `contextunity.core/config.py`.
2. **Extension**: Individual services extend the base model. For example, `contextunity.router` adds its `RouterConfig` with specific LLM timeout settings.
3. **Validation**: Environment strings are coerced into types (e.g., `LogLevel` enums) and validated at boot time. If a production environment is missing a required setting (or provides an invalid `redis://` when `rediss://` is required), the service **fails fast** before accepting traffic.

### Ansible Injection
In production, environment variables are injected natively via systemd `EnvironmentFile` templates (`roles/cu_service/templates/*.env.j2`).

```ini
# Auto-generated by Ansible
LOG_LEVEL=INFO
REDIS_URL=rediss://default:XYZ@redis-cluster.internal:6379/0
GRPC_PORT=50051
WORKER_CONCURRENCY=4
```


# ==========================================================================
# FILE: docs/website/src/content/docs/infra/services.md
# ==========================================================================

---
title: Infrastructure Services
description: Requirements and configurations for PostgreSQL, Redis, Temporal, and Secrets backends (Dev vs Prod).
---

ContextUnity relies on several external infrastructure services to manage state, orchestrate background tasks, and secure application secrets.

This document outlines how these services are configured for local development versus production deployments via Ansible.

---

## 1. Redis (Service Mesh Registry)

Redis serves as the centralized, high-performance state store for Service Discovery and Project Ownership.

### Development Setups
In standard development mode, Redis is completely **optional**. If `redis` is not installed or the server is unavailable, `ContextCore` fails open gracefully, allowing you to test LLM scripts locally without Docker.
If you *do* want Redis locally, a standard unencrypted container works fine:
```bash
export REDIS_URL="redis://localhost:6379/0"
```

### Production Setup (Ansible)
In production, Redis is **mandatory** to enforce Zero-Trust anti-spoofing.
Our Ansible playbooks (`infrastructure/ansible/roles/cu_service/templates/*.env.j2`) inject `REDIS_URL` automatically.

**TLS Requirement:** If your Redis is hosted on a managed cloud (e.g. AWS ElastiCache) or cross-VPC, you should explicitly set the `redis_url` variable in your Ansible inventory to use the secure scheme:
```yaml
# In your host_vars/prod.yml
redis_url: "rediss://default:SecurePassword123!@redis.internal.vpc:6379/0"
```
ContextCore's Pydantic config explicitly validates `rediss://` and will establish a cryptographically secure TLS tunnel.

---

## 2. PostgreSQL (Memory & Commerce)

PostgreSQL is the heavy lifter. It powers both the `ContextBrain` (Semantic Memory) and `ContextCommerce` (PIM), utilizing the `pgvector` extension for embeddings and `ltree` for taxonomies.

### Development Setups
Locally, developers use `docker-compose` to spin up a single Postgres instance:
```bash
export DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/brain"
export SYNC_DATABASE_URL="postgresql://postgres:postgres@localhost:5432/brain"
```

### Production Setup
Production environments run on heavily tuned instances (e.g. Google Cloud SQL or AWS RDS).

**Requirements for Prod:**
- **pgvector**: Must be explicitly installed on the cloud provider.
- **Connection Pooling**: Use `PgBouncer` to manage high volumes of concurrent gRPC requests, as every incoming ContextUnit stream can request multiple vector lookups.
- **Role-Level Security (RLS)**: The `brain_app` role used by the services **must not** have `SUPERUSER` or `BYPASSRLS` privileges. RLS is strictly enforced at the kernel level for Tenant Isolation.

---

## 3. Temporal (Background Execution)

`ContextWorker` relies purely on HashiCorp / Temporal.io for durable workflow execution (e.g., scraping 100k products).

### Development Setups
For local dev, you can use the Temporal CLI to spin up an ephemeral cluster in memory:
```bash
temporal server start-dev
export TEMPORAL_URL="localhost:7233"
export TEMPORAL_NAMESPACE="default"
```

### Production Setup
In production, Temporal requires its own isolated cluster (usually backed by Cassandra or PostgreSQL).

Ansible deployment automatically configures workers with:
```yaml
# In your Ansible configuration
temporal_host: "temporal-frontend.internal.vpc:7233"
temporal_namespace: "contextunity_prod"
```

Because Temporal traffic contains plain-text workflow arguments, **mTLS (Mutual TLS)** must be enabled between the ContextWorker pods and the Temporal Frontend in production.

---

## 4. Shield Secrets Vault

Rather than baking API keys into agent code, [ContextShield](../shield/overview/) provides secure Secrets retrieval via its Vault gRPC API. The storage layer underneath Shield is swappable based on environment.

### 1. EnvSecretStore (Dev / Open-Source)
The default. It statically loads secrets into Shield's memory exclusively from the environment.
```bash
# Prefix variables with SHIELD_SECRET_
export SHIELD_SECRET_OPENAI_API_KEY="sk-proj-123"
```
*Best for: Local testing or small single-tenant VM setups.*

### 2. PgSecretStore (Enterprise)
Stores secrets inside the primary PostgreSQL database, but encrypts them "at-rest" using a master key (e.g., from Cloud KMS or a secure env variable).
*Best for: Multi-tenant platforms where dynamically adding new API keys is required (via the admin dashboard), without restarting the service.*

### 3. VaultSecretStore (Enterprise)
Integrates directly with HashiCorp Vault. Shield queries Vault over mTLS.
*Best for: Huge enterprises where Security Ops centrally controls secret rotation independent of the ContextUnity app.*


# ==========================================================================
# FILE: docs/website/src/content/docs/infra/systemd.md
# ==========================================================================

---
title: Systemd Ansible Deployment
description: Native deployment strategy for ContextUnity infrastructure.
---

ContextUnity defines a **100% native systemd** deployment pipeline managed neutrally and idempotently via Ansible configuration management. Docker is strictly deprecated for operational service runtimes inside production deployments, ensuring that your host recovers robustly and performs bare-metal speed native memory management.

## Declarative Pipeline

1. **Host Environment Prep**: The `infrastructure/ansible` module securely bootstraps your host (LXC, VPS, cloud), installing basic dependencies such as `uv`, Git, and the optional static PostgreSQL/Redis core infrastructure elements.
2. **ContextUnity Sourcing**: The monorepo is idempotently cloned via `git`.
3. **Template Segregation**: Jinja2 bindings within the Ansible playbook inject target-specific `.env.services` parameters securely via `Ansible Vault`, completely bypassing plaintext configuration disk drops.
4. **Parameterized Service Grids**: Dynamic `systemd` templates iterate to spin up identical processes mapping to variable instance targets (`shared`, `commerce`, `news`).

## Systemd Process Orchestration

ContextUnity horizontal scalability pivots directly from native Linux templates `@`:

```ini
ExecStart=/opt/contextunity/services/cu/brain/uv run python -m contextbrain
Restart=on-failure
RestartSec=5s
TimeoutStopSec=30
```

Every service strictly enforces `Restart=on-failure` policies with a required `TimeoutStopSec=30` graceful shutdown capability. ContextUnity routes logging out of native system files to pipe logs exclusively onto `journald` to natively support global telemetry extraction loops.

## Systemd Credentials (Secret Hardening)

ContextUnity supports **`systemd-creds`** for encrypting secrets at rest. Instead of storing API keys and encryption keys in plaintext `.env` files, secrets are encrypted to `/etc/credstore.encrypted/` and decrypted at runtime by systemd into `CREDENTIALS_DIRECTORY`.

### How it works

1. **Ansible provisions encrypted credentials** during deployment:
   ```yaml
   # In cu_service role — deploy_one.yml
   - name: Provision encrypted systemd credentials
     shell: |
       echo -n "{{ item.value }}" | systemd-creds encrypt \
         --name={{ item.name }} - \
         /etc/credstore.encrypted/{{ svc }}_{{ item.name }}
     loop: "{{ svc_cfg.credentials | default([]) }}"
     no_log: true
   ```

2. **Systemd unit loads credentials** at service start:
   ```ini
   # In service.j2 template
   LoadCredentialEncrypted=shield_master_key:/etc/credstore.encrypted/shield_shield_master_key
   ```

3. **Service reads via `_read_credential()`** from `contextunity.core.config`:
   ```python
   from contextunity.core.config import _read_credential
   # Checks CREDENTIALS_DIRECTORY first, falls back to env var
   secret = _read_credential("shield_master_key", os.getenv("SHIELD_MASTER_KEY", ""))
   ```

### Secret Inventory

| Service | Credential | Env Fallback |
|---------|-----------|--------------|
| Shield | `shield_master_key` | `SHIELD_MASTER_KEY` |
| Shield | `shield_encryption_key` | `SHIELD_ENCRYPTION_KEY` |
| Router | `cu_project_secret` | `CU_PROJECT_SECRET` |
| Router | `redis_secret_key` | `REDIS_SECRET_KEY` |
| Worker | `redis_secret_key` | `REDIS_SECRET_KEY` |
| View | `django_secret_key` | `SECRET_KEY` |

### Ansible Configuration

Define credentials per service in your inventory:

```yaml
cu_services:
  shield:
    credentials:
      - { name: shield_master_key, value: "{{ vault_shield_master_key }}" }
      - { name: shield_encryption_key, value: "{{ vault_shield_encryption_key }}" }
  router:
    credentials:
      - { name: cu_project_secret, value: "{{ vault_cu_project_secret }}" }
      - { name: redis_secret_key, value: "{{ vault_redis_secret_key }}" }
```

:::note[Development]
Systemd credentials are **optional**. For local development, `.env` files work unchanged. The `_read_credential()` helper transparently falls back to environment variables when `CREDENTIALS_DIRECTORY` is not set.
:::

## Security Hardening

All service units include hardening directives:

```ini
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=/tmp /var/log/contextunity /opt/contextunity
PrivateTmp=true
```

Combined with `systemd-creds`, this ensures secrets are:
- **Encrypted at rest** on disk (`/etc/credstore.encrypted/`, mode `0700`)
- **Decrypted only in memory** by the service process
- **Never visible** in `.env` files, process environment listings, or Ansible logs (`no_log: true`)


# ==========================================================================
# FILE: docs/website/src/content/docs/projects/index.md
# ==========================================================================

---
title: Project Integration
description: Core architecture and manifest-driven integration logic for ContextUnity projects.
---

## Model

ContextUnity separates **shared services** (the platform) from **projects** (domain applications).

- Shared services (Brain, Router, Worker, Commerce) provide the common AI runtime
- Projects live in `~/Projects/cu-projects/` **outside** the monorepo
- Projects integrate via **manifest + gRPC** — never import service internals
- Each project has an `ai` optional dependency on `cu.core` — works without AI too
- A single `contextunity.project.yaml` manifest describes the entire integration contract

## Quick Start — Manifest-Driven Integration

### 1. Create the Manifest

Every project starts with `contextunity.project.yaml` at the project root:

```yaml
apiVersion: "contextunity/v1alpha6"
kind: "ContextUnityProject"

project:
  id: "my-project"
  name: "My Project"
  tenant: "my-project"

services:
  router: { enabled: true }
  brain: { enabled: true }
  shield: { enabled: true }
  zero: { enabled: true }

router:
  graph:
    my-project:
      nodes:
        - name: "planner"
          model: "openai/gpt-5-mini"
          model_secret_ref: "MY_API_KEY"
          prompt_ref: "src/app/prompts.py::SYSTEM_PROMPT"
        - name: "run_tool"
          tool_binding: "federated:my_sql_tool"
      edges:
        - from: "planner"
          to: "run_tool"
      config: {}
  policy:
    ai_model_policy:
      default_ai_model: "openai/gpt-5-mini"
    langfuse:
      tracing_enabled: false
```

`router.graph` is a **map** of graph id → graph definition. Tools are defined in Python (`@federated_tool`) and referenced as `federated:<name>`. Langfuse and model policy live under `router.policy`.

> **Full validated example:** `packages/core/src/contextunity/core/manifest/examples/contextunity.project.yaml` in the monorepo.

### 2. Bootstrap in One Call

```python
# Django apps.py — single entry point
from django.apps import AppConfig

class ChatConfig(AppConfig):
    name = "chat"
    def ready(self):
        import chat.tools  # Loads @federated_tool definitions
        from contextunity.core.sdk.bootstrap import bootstrap_django
        bootstrap_django()
```

This single call:
1. Auto-discovers and reads the manifest YAML
2. Resolves `prompt_ref` directly from referenced Python modules
3. Resolves `model_secret_ref` from env
4. Compiles per-node data into a flat bundle via `ArtifactGenerator`
5. Syncs API keys to Shield (if enabled)
6. Sends `RegisterManifest` gRPC to Router
7. Starts BiDi stream executor in a background daemon thread
8. Handles reconnection with exponential backoff

### 3. Define Federated Tools

The `import chat.tools` line ensures that Python evaluates your tool modules, triggering the decorators before the SDK collects them.

```python
# chat/tools.py
from contextunity.core.sdk.tools import federated_tool
from contextunity.core.sdk import FederatedToolCallContext

@federated_tool("my_sql_tool")
async def execute_my_sql(query: str, ctx: FederatedToolCallContext) -> dict:
    """All tools execute within your project process.
    The SDK automatically connects them to the Router via gRPC BiDi stream.
    """
    assert ctx.caller_tenant
    # Your database logic here...
    return {"status": "ok", "rows": []}
```

### 4. Set Environment Variables

```bash
# .env (project-level)
CU_ROUTER_GRPC_URL=localhost:50050
MY_API_KEY=sk-...
CU_PROJECT_SECRET=my-hmac-secret
```

`ProjectBootstrapConfig.from_env()` reads standard env vars automatically.

## Standard Service Ports

| Service | Port | Protocol | Env Variable |
|---------|------|----------|-------------|
| Router  | 50050 | gRPC | `CU_ROUTER_GRPC_URL` |
| Brain   | 50051 | gRPC | `CU_BRAIN_GRPC_URL` |
| Worker  | 50052 | gRPC | `CU_WORKER_GRPC_URL` |
| Shield  | 50054 | gRPC | `CU_SHIELD_GRPC_URL` |
| Zero    | 50055 | gRPC | `CU_ZERO_GRPC_URL` |

## Integration Patterns

### Pattern A: Manifest + SDK Bootstrap (Recommended)

The manifest-driven pattern is the canonical integration:

1. **Manifest** declares what the project needs (graph, tools, models, services)
2. **Tool definition** is done via the `@federated_tool` decorator.
3. **SDK bootstrap** handles everything automatically (`bootstrap_django` or `bootstrap_standalone`).

```python
from contextunity.core.sdk.tools import federated_tool
from contextunity.core.sdk import FederatedToolCallContext

@federated_tool("my_sql_tool")
async def execute_safe_query(sql: str, ctx: FederatedToolCallContext) -> dict:
    """Project-side tool execution — runs in YOUR process."""
    assert ctx.caller_tenant
    return run_query(sql)
```

### Pattern B: SDK Router Client (Runtime Requests)

For per-request calls to the Router (chat dispatch, agent execution), never manually open gRPC channels or mint tokens. Use the SDK clients (`SyncRouterClient` or `AsyncRouterClient`) which automatically handle metadata, token minting, and tracing headers:

```python
from contextunity.core.sdk.clients.router import SyncRouterClient

def call_ai(messages: list, user_id: str):
    # The client automatically mints a short-lived ContextToken,
    # manages the gRPC channel, and resolves platform settings.
    with SyncRouterClient() as client:
        result, metrics = client.execute_agent(
            graph_name="my-project",
            payload={"messages": messages},
            metadata={"user_id": user_id}
        )
        return result
```

### Pattern C: Brain SDK (Knowledge Store)

```python
from contextunity.core import BrainClient

brain = BrainClient(host="localhost:50051")

# Search
results = await brain.search(tenant_id="my-project", query_text="...", limit=10)

# Upsert
item_id = await brain.upsert(tenant_id="my-project", content="...", source_type="document")
```

## API Key Secret Flow

API keys declared via `model_secret_ref` in manifest nodes are handled automatically:

| Shield Status | Flow | Security |
|---------------|------|----------|
| **Shield ON** (production) | SDK → Shield `PutSecret` → Router gets keys from Shield at LLM call time | ✅ Keys never in bundle |
| **Shield OFF** (dev) | SDK includes keys inline in bundle → Router stores in memory | ⚠️ Warning emitted |
| **Single-tenant** | Router uses its own env keys → no `model_secret_ref` needed | ✅ Simplest setup |

## Token Permissions Reference

| Operation | Required Permissions | Notes |
|---|---|---|
| Register manifest | `tools:register:{tenant}` | SDK handles this automatically |
| Open BiDi stream | `stream:executor` | For federated tool execution |
| Dispatch (AI execution) | `router:execute`, `tool:{name}`, `brain:read` | Specific tool permission (not wildcard!) |
| Brain search | `brain:read` | |
| Brain write | `brain:read`, `brain:write` | |

> **Security model:** Always-on ContextToken-based auth. HMAC for open-source, Ed25519/Shield for enterprise.
> `tool:*` wildcard works but logs a warning — use specific `tool:{name}` in production.

## Project Structure Convention

```
cu-projects/<name>/
├── contextunity.project.yaml   # ← Manifest (source of truth)
├── src/                        # Application code
│   ├── <project>/              # Django/FastAPI project
│   ├── chat/                   # AI chat app (apps.py, views.py, prompts.py)
│   └── manage.py
├── AGENTS.md                   # Agent guidelines
├── .agents/skills/              # Project-specific skills
├── pyproject.toml              # Dependencies (cu.core as optional ai extra)
├── example.env                 # Template (safe to commit)
├── .env                        # Active config (gitignored)
├── mise.toml                   # Task runner (serve, migrate, lint, test)
├── docker-compose.yml          # Local services (PostgreSQL, Redis)
└── deploy/                     # Production deployment configs
```

## Common Mistakes

| Mistake | Fix |
|---------|-----|
| Model/prompt config in settings.py | All model/prompt/tool config belongs in `contextunity.project.yaml` |
| `project_id` as a constructor param | SDK reads `project_id` from manifest's `project.id` automatically |
| Scattered `os.getenv()` for service URLs | Use `ProjectBootstrapConfig.from_env()` — reads all canonical env vars |
| API keys only in Router's `.env` | Project API keys go in **project's** `.env` — synced to Shield at startup |
| `rlm_api_key` in gRPC payload | **Never pass keys in payloads.** Router resolves from Shield → env fallback |
| `dict(response.payload)` | Use `MessageToDict(response.payload)` |
| `from contextunity.core.sdk import BrainClient` | Use `from contextunity.core import BrainClient` |
| `timeout=60` for dispatch | Use **120–180s** for multi-iteration ReAct agents |
| `tool:*` wildcard in production | Use specific `tool:execute_my_sql` — wildcard logs a warning |
| `from contextunity.router import ...` in project | Projects MUST NOT import router internals — use gRPC + manifest |
| `cu.core` as main dep | Use optional `ai` extra — project works without AI |
| `grpc.insecure_channel()` directly | Use `create_channel_sync()` from `cu.core.grpc_utils` — TLS-aware |

## Special Deployments

- **PII-sensitive projects** use two-database architecture: clean DB (LLM-forbidden) + anonymized DB (LLM-accessible)
- **Multi-tenant projects** use `tenant_id` for data isolation in shared services
- **Project-specific Temporal workflows** register via Worker agent registry


# ==========================================================================
# FILE: docs/website/src/content/docs/quickstart.md
# ==========================================================================

---
title: Quick Start
description: Bootstrap the open-source ContextUnity stack from GitHub (Core, Brain, Router, Worker) using uv.
---

## What this covers

This guide is for the **open-source** services that ship as separate Git repositories under the [ContextUnity](https://github.com/ContextUnity) organization:

| Component | GitHub repository | Installable package name (PyPI) |
|-----------|-------------------|----------------------------------|
| **ContextUnity Core** | [`ContextUnity/contextunity-core`](https://github.com/ContextUnity/contextunity-core) | `contextunity-core` *(coming to PyPI)* |
| **ContextBrain** | [`ContextUnity/contextbrain`](https://github.com/ContextUnity/contextbrain) | `contextunity-brain` *(coming to PyPI)* |
| **ContextRouter** | [`ContextUnity/contextrouter`](https://github.com/ContextUnity/contextrouter) | `contextunity-router` *(coming to PyPI)* |
| **ContextWorker** | [`ContextUnity/contextworker`](https://github.com/ContextUnity/contextworker) | `contextunity-worker` *(coming to PyPI)* |

**Today:** clone the repositories and install with **[uv](https://docs.astral.sh/uv/)**, wiring **Core** into the other three via a **local path** source (below). **PyPI-only** installs for the same package names are planned; when they land, you will be able to `uv add contextunity-core` (and peers) without cloning Core first.

---

## Prerequisites

- **Python 3.13+**
- **[uv](https://docs.astral.sh/uv/)**
- **PostgreSQL 16+** with `vector` and `ltree` extensions (Brain)
- **Redis** (Router — typical local setup)
- **Temporal** in dev mode (Worker — `temporal server start-dev`, or your own cluster)

---

## 1. Clone the four repositories

Use a **sibling directory layout** so each service can reference Core with a short relative path:

```bash
mkdir contextunity && cd contextunity

git clone https://github.com/ContextUnity/contextunity-core.git
git clone https://github.com/ContextUnity/contextbrain.git
git clone https://github.com/ContextUnity/contextrouter.git
git clone https://github.com/ContextUnity/contextworker.git
```

---

## 2. ContextUnity Core (kernel)

**Repository:** [github.com/ContextUnity/contextunity-core](https://github.com/ContextUnity/contextunity-core)

```bash
cd contextunity-core
uv sync
uv run pytest
```

- **CLI:** `contextunity-core` (see `--help` after install).
- **Imports:** `contextunity.core` (types, gRPC stubs, `RouterClient` / `BrainClient`, tokens).

---

## 3. Point Brain, Router, and Worker at your Core clone

Until `contextunity-core` is consumed from PyPI alone, add a **path source** in each service repository’s `pyproject.toml` (paths assume the sibling layout from step 1):

```toml
[tool.uv.sources]
contextunity-core = { path = "../contextunity-core" }
```

Adjust `../contextunity-core` if your directories differ. Then run `uv sync` in each service checkout so the resolver picks up the local kernel.

---

## 4. ContextBrain

**Repository:** [github.com/ContextUnity/contextbrain](https://github.com/ContextUnity/contextbrain)

```bash
cd ../contextbrain
uv sync

createdb brain
psql brain -c "CREATE EXTENSION IF NOT EXISTS vector;"
psql brain -c "CREATE EXTENSION IF NOT EXISTS ltree;"
uv run alembic upgrade head

export BRAIN_DATABASE_URL="postgresql://USER:PASS@localhost:5432/brain"
export EMBEDDER_TYPE="openai"
export OPENAI_API_KEY="sk-..."   # when using OpenAI embeddings

uv run python -m contextunity.brain
# equivalent: uv run contextbrain
```

Defaults and full tables of environment variables are in the **ContextBrain** repository `README.md`.

---

## 5. ContextRouter

**Repository:** [github.com/ContextUnity/contextrouter](https://github.com/ContextUnity/contextrouter)

```bash
cd ../contextrouter
uv sync

export REDIS_URL="redis://localhost:6379/0"
export CU_BRAIN_GRPC_URL="localhost:50051"
export CU_ROUTER_DEFAULT_LLM="openai/gpt-5-mini"
export OPENAI_API_KEY="sk-..."

uv run python -m contextunity.router
# equivalent: uv run contextrouter
```

Clients (and Core’s defaults) typically use **`CU_ROUTER_GRPC_URL`** (for example `localhost:50050`) to reach the Router gRPC endpoint. Match that to the address and port your Router process listens on; see the **ContextRouter** `README.md` and [Router configuration](/router/configuration/).

---

## 6. ContextWorker (optional)

**Repository:** [github.com/ContextUnity/contextworker](https://github.com/ContextUnity/contextworker)

```bash
cd ../contextworker
uv sync

export TEMPORAL_HOST="localhost:7233"

uv run python -m contextunity.worker
# Temporal worker loop, if you use the CLI flags from the Worker README:
# uv run python -m contextunity.worker --temporal
```

Use **`contextworker`** for Typer-based CLI entrypoints where documented in the Worker repository.

---

## 7. Next steps

- [Architecture](/architecture/) — how the pieces fit together
- [ContextUnit](/concepts/contextunit/) — request envelope
- [ContextToken](/concepts/contexttoken/) — capabilities and auth
- [ContextUnity Core](/core/) — SDK and gRPC contracts
- [ContextRouter](/router/) — agents and graphs
- [ContextBrain](/brain/) — memory and RAG backends

To call Router from Python after it is running, configure **`CU_ROUTER_GRPC_URL`** and use **`RouterClient`** / **`SyncRouterClient`** from `contextunity.core` as described in [Core SDK](/core/sdk/).


# ==========================================================================
# FILE: docs/website/src/content/docs/roadmap/spatial.md
# ==========================================================================

---
title: ContextSpatial
description: Outer-world interaction layer — voice, geospatial, vision, and AR/VR capabilities (planned).
---

:::note[Roadmap]
ContextSpatial is in the architectural design phase. All features below are **planned** — none are implemented yet.
:::

ContextSpatial will extend the ContextUnity ecosystem into the **physical world** — bridging AI agents with voice, location, vision, and augmented reality.

## Planned Capabilities

### Voice & Telephony
- **LiveKit SFU** — Real-time audio streaming via WebRTC
- **Native Voice LLMs** — Direct binding to OpenAI Realtime API and Gemini Live Bidi-streams, bypassing the traditional STT → LLM → TTS stack
- **Semantic Interrupts** — Voice agents maintain active conversational state with ContextRouter, firing tool operations mid-conversation

### Geospatial Intelligence
- **PostGIS Spatial Indexing** — Proximity search, geofencing, and polygon operations
- **Location-Aware Search** — Geographic dimensions added to Brain semantic search
- **Map Enrichment** — Geocoding, reverse geocoding, and POI resolution

### Vision & Recognition
- **Visual Search** — Image-based product and entity recognition
- **Document Processing** — OCR and document understanding pipelines

### AR/VR
- **Spatial Computing** — Augmented reality overlays powered by ContextBrain knowledge

## Architecture Concept

![roadmap-spatial](../../../assets/diagrams/roadmap-spatial.svg)


# ==========================================================================
# FILE: docs/website/src/content/docs/roadmap/workshop.md
# ==========================================================================

---
title: ContextWorkshop
description: Pipeline factory and meta-compiler — planned service.
---

:::note[Roadmap]
ContextWorkshop is in the planning and architectural design phase.
:::

ContextWorkshop will automate the creation of AI pipelines by compiling declarative YAML blueprints into durable Temporal workflow code.

## Planned Features

### Pipeline DSL
Introduction of `workshop/v1` pipeline schemas specifying `source`, `transform`, and `agent` stages declaratively.

### Visual-to-Code Compilation
Transform UI-generated YAML blueprints into isolated Temporal workflow code files. Input (IMAP, webhook) and output (vector store, Postgres) stages compiled automatically.

### AI-Driven Graph Generation
Embed LangGraph code generators within the compiler to synthesize custom retrieval or classification logic dynamically based on the pipeline description.

### Infrastructure Automation
Direct deployment output — standalone artifacts ready for `docker compose` or Pulumi deployment to separate hosting zones.

### DevTools MCP
Model Context Protocol server for technical documentation ingestion into ContextBrain, staleness measurement, and autonomous linter/formatter triggers.

## Architecture Concept

![roadmap-workshop](../../../assets/diagrams/roadmap-workshop.svg)


# ==========================================================================
# FILE: docs/website/src/content/docs/router/agents.md
# ==========================================================================

---
title: Agent Orchestration
description: LangGraph-based agent definition and LLM provider routing.
---

contextunity.router uses [LangGraph](https://github.com/langchain-ai/langgraph) for agent orchestration. Each agent is a state machine that processes requests through a series of nodes with conditional routing.

## Model Registry & Fallbacks

contextunity.router never hardcodes LLM provider clients (like `openai.ChatCompletion`). Instead, all AI generation is routed through a unified **Model Registry**.

This registry ensures high availability. If the primary model (e.g., `openai/gpt-5-mini`) experiences a rate limit or a 500 error from the provider, the registry automatically retries against the configured `fallback_keys` (e.g., Anthropic or Vertex) without failing the user request.

### Policy: models and Langfuse

Model keys belong next to **`router.policy.ai_model_policy`** (`default_ai_model`, `default_model_secret_ref`, fallbacks). Langfuse belongs only under **`router.policy.langfuse`**: optional **`tracing_enabled`**, and **`public_key_ref` / `secret_key_ref`** (optional **`host_ref`**) whose values are **env var names** (same convention as `model_secret_ref` on nodes). Do not use a top-level `langfuse_tracing_enabled` field on `policy` — it is not part of the schema and will fail validation.

Bootstrap resolves those env var names from the process environment and can sync values to Shield; runtime tracing still follows Router and token rules.

**Project Fallbacks:**
Projects specify their own `fallback_keys` array when defining an LLM node in the `contextunity.project.yaml` manifest. The Router then automatically handles rate limits or provider outages by cycling through the node's explicit fallback constraints.

**Global Architecture Fallback:**
If a project omits `fallback_keys`, the graph will normally fail if the primary model errors out. However, Router administrators can configure `CU_ROUTER_ALLOW_GLOBAL_FALLBACK=true` along with `CU_ROUTER_FALLBACK_LLMS`. This creates a global safety net that intercepts failures using the Router's own baseline models.

```python
from contextunity.router.modules.models import model_registry

model = model_registry.get_llm_with_fallback(
    key="openai/gpt-5-mini",
    fallback_keys=["anthropic/claude-sonnet-4", "vertex/gemini-2.5-flash"],
    strategy="fallback",
    config=config,
)

response = await model.generate(request)
```

### Supported Providers

| Provider | Models | Backend |
|----------|--------|---------|
| **OpenAI** | GPT-5, GPT-5-mini, o1, o3 | `openai.py` |
| **Anthropic** | Claude Sonnet 4, Haiku | `anthropic.py` |
| **Vertex AI** | Gemini 2.5 Flash/Pro | `vertex.py` |
| **Groq** | Llama (ultra-fast inference) | `groq.py` |
| **Perplexity** | Sonar (web-grounded) | `perplexity.py` |
| **RLM** | Recursive Language Model | `rlm.py` |
| **HuggingFace** | HF Inference / Hub | `huggingface.py` |
| **OpenRouter** | Multi-provider gateway | `openrouter.py` |
| **Local** | Ollama, vLLM (OpenAI-compat) | `local_openai.py` |
| **RunPod** | Serverless inference | `runpod.py` |

## Agent Graphs (State Machines)

ContextRouter executes agent workflows as LangGraph state machines. Projects register graph topology declaratively via `contextunity.project.yaml`; Router compiles and caches each graph per tenant.

This provides:
1. Deterministic state transitions per node.
2. Conditional routing via `condition_key` / `condition_map`.
3. Typed execution telemetry (`tool_result`) for observability.

![router-agents](../../../assets/diagrams/router-agents.svg)

### Manifest-Driven Graph Registration

Project manifests use a graph map under `router.graph`:

```yaml
router:
  # Optional fallback graph when caller omits graph id
  default_graph: "analytics"
  graph:
    analytics:
      template: "yaml:retrieval_augmented"
      overrides:
        generate:
          config:
            model: "openai/gpt-5-mini"
```

### Project-Authored Local Graphs

For project-specific topology, define an inline graph with explicit nodes and edges:

```yaml
router:
  graph:
    newsroom:
      nodes:
        - name: "planner"
          type: "llm"
          model: "openai/gpt-5-mini"
        - name: "agent"
          type: "agent"
          model: "openai/gpt-5-mini"
          tools:
            - "federated:store_outputs"
          config:
            tool_choice: "auto"
            max_tool_calls: 5
        - name: "store"
          tool_binding: "federated:store_outputs"
      edges:
        - from: "__start__"
          to: "planner"
        - from: "planner"
          to: "agent"
        - from: "agent"
          to: "store"
```

Tool bindings are namespaced:
- `platform:<tool_name>`
- `federated:<tool_name>`

Node types are explicit:
- `llm` — one direct model call, no tool-calling loop
- `agent` — model call with an explicit `tools` or `toolkits` allowlist
- `tool` — deterministic execution of one `tool_binding`
- `platform` — internal ContextUnity platform tool

See [Graph Compiler & Templates](/router/graph-compiler/) for the full compiler contract.


## Plugin System

To extend contextunity.router with custom capabilities beyond the core bundle — custom tools, LLM providers, data connectors, or processing transformers — the architecture uses a declarative [Plugin System](./yaml-plugins) with capability-mediated `PluginContext` access.

Plugins are self-contained directories with a `plugin.yaml` manifest and a Python entry point. See the [Plugin System](./yaml-plugins) page for the full API reference, security model, and code examples.


# ==========================================================================
# FILE: docs/website/src/content/docs/router/bidi-execution.md
# ==========================================================================

---
title: Federated BiDi Execution
description: Inversion of Control with bidirectional gRPC streams.
---

ContextRouter introduces **Manifest-Driven Federated Tool Execution**—an Inversion of Control pattern that transforms the Router from a monolith into a pure *Cognition Orchestrator*.

Instead of passing sensitive credentials (like database DSNs) directly into the Router for hardcoded local execution, projects declare their execution capabilities and handle the workloads securely on their own side of the network boundary.

## How It Works

1. **Manifest Registration**: Your project's SDK parses its local `contextunity.project.yaml` file, compiles the `execution: federated` tool signatures, and negotiates with the Router. No credentials ever leave your infrastructure.
2. **BiDi Stream Creation**: The projectSDK automatically establishes a long-lived bidirectional gRPC stream with the Router. It announces itself as ready to handle execution requests.
3. **Intent Dispatch**: When the cognitive engine (LLM) decides to use a federated tool (such as running a SQL query against your internal database), the Router delegates the payload down the BiDi stream.
4. **Local Execution**: The project SDK intercepts this payload, executes it within its protected boundary using its native credentials, and streams the result back natively through the protocol.

## Why use BiDi Execution?

- **Zero-Knowledge Architecture**: ContextUnity never touches your database. Passwords never traverse the internet. 
- **Blast Radius Control**: Validation and execution happen natively within your process. If necessary, you can establish fallback read-only database connections or human-in-the-loop manual approval gates.
- **Enterprise On-Premise**: Deploy lightweight local containers into strict corporate networks that open outbound gRPC streams to ContextRouter without fighting complex inbound firewall exceptions.

## Federated Toolkits (v2)

To manage growing numbers of federated tools cleanly, projects use **Federated Toolkits**, a class-based approach grouping state and logic under strict Pydantic execution bounds.

Instead of writing dozens of standalone functions, toolkits provide modularity:

```python
from contextunity.core.sdk.toolkit import FederatedToolkit, tool
import aiosqlite

class DatabaseToolkit(FederatedToolkit, stateful=True):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.db = aiosqlite.connect("file.db")

    @tool(timeout=120, retries=3)
    async def run_query(self, query: str):
        # self.ctx Contains the FederatedToolCallContext!
        return await self.db.execute(query)
```

Toolkits are bound at configuration time in the consumer project's manifest (`contextunity.project.yaml`):

```yaml
router:
  toolkits:
    - name: GlobalDefaultsToolkit  # Applies to all graphs
  graph:
    commerce_pipeline:
      toolkits:
        - name: DatabaseToolkit
          exclude: ["destructive_query"]
          overrides:
            run_query:
              timeout: 600
```

ContextUnity SDK manages singleton sharing (when `stateful=True`), transparent context injection, runtime retries via the BiDi loop, and graph-specific inclusion parameters automatically.


# ==========================================================================
# FILE: docs/website/src/content/docs/router/configuration.md
# ==========================================================================

---
title: Router Configuration
description: Environment variables and settings for contextunity.router.
---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `ROUTER_PORT` | `50050` | gRPC server port |
| `REDIS_URL` | `redis://localhost:6379/0` | Service discovery and persistence (auto-registers Router) |
| `REDIS_SECRET_KEY` | — | Encryption key for discovery registry |
| `CU_BRAIN_GRPC_URL` | — | Optional override for contextunity.brain host |
| `CU_SHIELD_GRPC_URL` | — | Optional override for contextunity.shield host |
| `CU_ROUTER_DEFAULT_LLM` | `openai/gpt-5-mini` | Router baseline LLM (used internally or if graph provides none) |
| `CU_ROUTER_FALLBACK_LLMS` | — | Comma-separated global fallback chain for the Router |
| `CU_ROUTER_ALLOW_GLOBAL_FALLBACK` | `false` | Allow Router's fallback chain to apply to projects missing `fallback_keys` |
| `OPENAI_API_KEY` | — | OpenAI API key (global fallback) |
| `ANTHROPIC_API_KEY` | — | Anthropic API key (global fallback) |
| `INCEPTION_API_KEY` | — | Inception Labs (Mercury-2) key (global fallback) |
| `GOOGLE_PROJECT_ID` | — | Google Cloud project for Vertex AI |
| `GROQ_API_KEY` | — | Groq API key (global fallback) |
| `PERPLEXITY_API_KEY` | — | Perplexity API key (global fallback) |
| `DEBUG_PIPELINE` | `0` | Enable pipeline debug logs |
| `DEBUG_WEB_SEARCH` | `0` | Enable web search debug logs |

## API Key Resolution

Router resolves API keys for LLM providers using a **two-tier fallback chain**:

| Priority | Source | Path / Variable | When |
|----------|--------|-----------------|------|
| **1** | contextunity.shield | `{tenant}/api_keys/{provider}` | Project synced keys at startup |
| **2** | Router env | `OPENAI_API_KEY`, `INCEPTION_API_KEY`, etc. | Shield unavailable or key not found |

**How it works:**
1. Each project manages its own model + API key pairs in its `.env` file.
2. At startup, the project's `apps.py` registers tools with Router and receives `shield_url`.
3. Project syncs its API keys to Shield via `PutSecret({tenant}/api_keys/{provider}, key)`.
4. At runtime, Router calls `shield_get_secret({tenant}/api_keys/{provider})` to resolve the key.
5. If Shield is unavailable or returns no key, Router **falls back to its own env keys** (e.g. `INCEPTION_API_KEY`).

This means:
- **With Shield**: Full tenant isolation. Each project has its own keys per provider.
- **Without Shield**: All projects share Router's global env keys. Fine for dev or single-project setups.
- **Mixed**: Some providers resolved from Shield, others from Router env.

:::note
Router **never stores** secrets in memory. Every key fetch is a direct Shield gRPC call. If Router's process memory is dumped, no project secrets are exposed.
:::

## Agent Configuration

Agents are configured via `AgentConfig` objects stored in contextunity.view's database. Each agent specifies:

- **LLM provider** — which model to use
- **Allowed tools** — which tools the agent can invoke
- **System prompt** — base personality and instructions
- **Temperature** — LLM temperature setting
- **Fallback models** — backup providers if primary fails

## Running

```bash
# Start gRPC server
uv run python -m contextunity.router

# With custom port
ROUTER_PORT=50099 uv run python -m contextunity.router
```


# ==========================================================================
# FILE: docs/website/src/content/docs/router/cortex.md
# ==========================================================================

---
title: Cortex Pipeline
description: The LangGraph RAG pipeline — query extraction, intent detection, retrieval, and generation.
---

The **Cortex** is ContextRouter's AI orchestration layer. All graph logic — RAG, SQL analytics, commerce, and news processing — lives here. Cortex uses the **Graph Compiler** to transform declarative YAML templates into executable LangGraph state machines.

## How Graphs Work

Every graph in Cortex follows the same lifecycle:

1. **Template loading** — YAML parsed and validated via Pydantic (`TemplateDefinition`)
2. **Override merging** — consumer project overrides merged with template defaults
3. **Node compilation** — each node dispatched via `PlatformToolRegistry` based on `tool_binding`
4. **Security wrapping** — every node wrapped by `make_secure_node()` with token scope enforcement
5. **Execution** — compiled `StateGraph` processes messages through the node pipeline

```
YAML Template → Template Loader → Override Merge → Node Compilation → StateGraph
                                                                          ↓
                                                        Security-Wrapped Execution
```

## Pipeline Flow (RAG)

The default `retrieval_augmented` template processes queries through:

```
extract_query → detect_intent ─┬─→ retrieve → suggest ─┐
                                ├─→ ground ──────────────→ reflect → __end__
                                ├─→ generate ────────────→ reflect → __end__
                                ├─→ plan → execute_sql → verify → visualize → reflect
                                └─→ no_results → __end__
```

## Node Types

| Type | Description | Example |
|------|------------|---------|
| `platform` | Internal Router capability (LLM, retrieval, classification) | `router_classify`, `router_generate` |
| `federated` | Executes on consumer project via BiDi gRPC stream | `export_products`, `store_news_results` |
| `llm` | Direct LLM call with prompt + model config | Custom classifier prompt |

## Nodes

Each node is a **platform tool** registered in `PlatformToolRegistry`. The business logic is preserved in the node implementation files — only the graph wiring is replaced by YAML.

### RAG Pipeline Nodes

| Node | Tool Binding | What it does |
|------|-------------|-------------|
| `extract_query` | `router_extract_query` | Reads latest `HumanMessage`, initialises 12 default state keys |
| `detect_intent` | `router_detect_intent` | LLM intent classification with taxonomy enrichment |
| `retrieve` | `router_retrieve` | Full RAG pipeline — vector search + reranking + graph facts |
| `ground` | `router_ground` | Google Search grounding with context assembly |
| `generate` | `router_generate` | Multi-source prompt assembly with citation formatting |
| `reflect` | `router_reflect` | Self-evaluation, quality scoring, retry decision |
| `suggest` | `router_suggest` | Search suggestion generation |
| `no_results` | `router_no_results` | Empathetic no-results response |

### SQL Analytics Nodes

| Node | Tool Binding | What it does |
|------|-------------|-------------|
| `plan` | `router_sql_plan` | Generates SQL from natural language question |
| `execute_sql` | `router_sql_execute` | Executes SQL with timeout + row limits |
| `verify` | `router_sql_verify` | Validates results for correctness |
| `visualize` | `router_sql_visualize` | Formats output (table, chart, markdown) |

### Universal Content Tools

These tools are domain-agnostic — any project can compose them:

| Tool Binding | Capability |
|-------------|-----------|
| `router_classify` | Taxonomy / intent classification against a schema |
| `router_generate_content` | Structured content generation from prompt + context |
| `router_review_content` | Quality review + correction pass |
| `router_filter_content` | Content filtering / validation against criteria |
| `router_plan_content` | Editorial / batch planning from item set |
| `router_match_semantic` | Semantic similarity matching + reranking |

### Intent Detection

The `detect_intent` node uses a fast LLM to classify the user's query and route to the appropriate pipeline path:

| Intent | Description | Route |
|--------|-------------|-------|
| `rag_and_web` | Questions requiring knowledge retrieval | `retrieve` → `generate` |
| `sql_analytics` | Data questions answerable via SQL | `plan` → `execute_sql` |
| `translate` | Translation requests | `generate` (direct) |
| `summarize` | Summarisation requests | `generate` (direct) |
| `identity` | Questions about the assistant itself | `generate` (direct) |

The node also performs **taxonomy enrichment** — matching the user query against a `canonical_map` to detect concepts and strengthen retrieval queries.

## Domain Templates

### Gardener (Product Normalisation)

```
__start__ → fetch_products → deterministic_pass → classify → write_results → __end__
```

Uses `router_classify` for LLM taxonomy classification. Domain-specific logic (deterministic pass) runs as a federated tool on the consumer side.

### Enricher (Product Enrichment)

```
__start__ → prepare → enrich → review → __end__
```

Uses `router_generate_content` for LLM content generation and `router_review_content` for quality review.

### News Pipeline

```
__start__ → harvest → filter → plan → generate → store → __end__
```

Uses `router_filter_content`, `router_plan_content`, and `router_generate_content` for the LLM processing stages.

## Debugging

Enable pipeline debug logging:

```bash
export DEBUG_PIPELINE=1    # Per-node structured logs
export DEBUG_WEB_SEARCH=1  # Raw CSE result previews
```

Output format:
```
PIPELINE extract_query | user_query="How does RAG work?"
PIPELINE detect_intent.out | intent=rag_and_web taxonomy_concepts=["RAG"]
PIPELINE retrieve.out | docs=5 books=3 videos=1 qa=1 web=0
PIPELINE generate.out | assistant_chars=450 web_sources=0
```

## Further Reading

- [Graph Compiler & Templates](/router/graph-compiler/) — deep dive into YAML templates and platform tools
- [Dispatcher & Security](/router/dispatcher/) — gRPC service and token validation
- [Tool System](/router/tools/) — tool registration and bi-directional streams


# ==========================================================================
# FILE: docs/website/src/content/docs/router/dispatcher.md
# ==========================================================================

---
title: Dispatcher & Security
description: gRPC service, token validation, and secure request dispatch.
---

The Dispatcher is ContextRouter's gRPC service layer — it receives incoming requests, validates tokens, and routes them to the appropriate LangGraph agent.

## gRPC Service

The Dispatcher exposes the core operations of the Router. The primary methods take a [ContextUnit](../../concepts/glossary/#contextunit) and return one or stream them back.

```protobuf
service RouterService {
    rpc ExecuteAgent(ContextUnit) returns (ContextUnit);
    rpc StreamAgent(ContextUnit) returns (stream ContextUnit);
    rpc ExecuteDispatcher(ContextUnit) returns (ContextUnit);
    rpc StreamDispatcher(ContextUnit) returns (stream ContextUnit);
    rpc RegisterTools(ContextUnit) returns (ContextUnit);
    rpc DeregisterTools(ContextUnit) returns (ContextUnit);
    rpc ToolExecutorStream(stream ContextUnit) returns (stream ContextUnit);
}
```

### ExecuteAgent / StreamAgent
Used when you force the execution of a specific graph (e.g., you explicitly want the `gardener` or `matcher` agent to run, bypassing intent detection).

### ExecuteDispatcher / StreamDispatcher
Used for open-ended interactions. Passes the request to a central routing graph. The `detect_intent` node will analyze the user's prompt and automatically decide which sub-agent is best suited to handle it.

### RegisterTools / DeregisterTools
Register and deregister external tools for LLM function calling.

### ToolExecutorStream
Bi-directional streaming for external tool execution. External projects connect to Router via persistent bidi-streams, allowing the agent to invoke tools on the client side (e.g., SQL queries on a local database) without exposing credentials.

## Security Flow

![router-dispatcher](../../../assets/diagrams/router-dispatcher.svg)

## Token Validation & Shield

Before any gRPC request reaches the logic layer, it must survive the Interceptor chain.

As detailed in the [Security Integration](../../core/security/) guide, the Router verifies the `ContextToken` mathematically.

1. Extract `authorization` header from metadata
2. Verify token (Ed25519 signature or Shield delegation)
3. Check `is_expired()`
4. Validate `can_access_tenant(tenant_id)`
5. Inject validated token into the request context

## AI Firewall (Enterprise / Pro Module)

When ContextShield is configured as the Enterprise AI Firewall, Router delegates security checks via a gRPC `Scan` call in `service/shield_check.py`. In the Open Source version, this module fails-open and permits request execution directly.

```python
from contextunity.router.service.shield_check import check_user_input

# Scan input for prompt injection and jailbreaks via ContextShield
scan_result = await check_user_input(
    user_input=text,
    request_id=request_id,
    tenant=tenant_id
)

if scan_result.blocked:
    raise SecurityError(f"Blocked by Shield (Pro): {scan_result.reason}")
```

**Note:** The Router uses a **Token as Single Point of Truth (SPOT)** pattern, meaning the caller's JWT is forwarded to Shield to attribute the security scan correctly. For this to succeed, tokens possessing `router:execute` implicitly inherit the `shield:check` authority necessary to be scanned.


# ==========================================================================
# FILE: docs/website/src/content/docs/router/examples.md
# ==========================================================================

---
title: Router Manifest Examples
description: Canonical ContextUnity router graph manifest patterns.
---

These examples use the clean v1alpha6 graph contract:

- Inline graphs omit `template` and `builtin`; `nodes` and `edges` define the topology.
- `template: yaml:<name>` owns topology in the Router template and accepts `overrides` only.
- `builtin: dispatcher` selects a platform-owned graph.
- `type: llm` is one direct model call.
- `type: agent` is a model call with an explicit tool allowlist.
- `type: tool` executes one `tool_binding`.

## Local Single Tool

```yaml
router:
  default_graph: analytics
  graph:
    analytics:
      nodes:
        - name: planner
          type: llm
          model: openai/gpt-5-mini
          prompt_ref: src/prompts.py::PLANNER_PROMPT

        - name: query_database
          type: tool
          tool_binding: federated:medical_sql

        - name: verifier
          type: llm
          model: openai/gpt-5-mini
          prompt_ref: src/prompts.py::VERIFIER_PROMPT

      edges:
        - from: __start__
          to: planner
        - from: planner
          to: query_database
        - from: query_database
          to: verifier
        - from: verifier
          to: __end__
```

## Local Agent With One Tool

```yaml
router:
  default_graph: assistant
  graph:
    assistant:
      nodes:
        - name: medical_agent
          type: agent
          model: openai/gpt-5-mini
          prompt_ref: src/prompts.py::AGENT_PROMPT
          tools:
            - federated:medical_sql
          config:
            tool_choice: auto
            max_tool_calls: 5

      edges:
        - from: __start__
          to: medical_agent
        - from: medical_agent
          to: __end__
```

## Local Agent With Toolkit

```yaml
router:
  graph:
    research:
      nodes:
        - name: research_agent
          type: agent
          model: openai/gpt-5-mini
          toolkits:
            - MedicalToolkit
          config:
            tool_choice: auto
            max_tool_calls: 8

      edges:
        - from: __start__
          to: research_agent
        - from: research_agent
          to: __end__
```

## YAML Template With Overrides

```yaml
router:
  graph:
    rag:
      template: yaml:retrieval_augmented
      overrides:
        detect_intent:
          config:
            temperature: 0.1
        generate:
          config:
            model: openai/gpt-5-mini
```

`nodes` and `edges` are not valid here. Add or remove nodes by creating a new template or by switching to an inline graph.

## Multi-Graph

```yaml
router:
  default_graph: rag
  toolkits:
    - SearchToolkit

  graph:
    rag:
      template: yaml:retrieval_augmented

    assistant:
      nodes:
        - name: agent
          type: agent
          model: openai/gpt-5-mini
          toolkits:
            - SearchToolkit
      edges:
        - from: __start__
          to: agent
        - from: agent
          to: __end__
```


# ==========================================================================
# FILE: docs/website/src/content/docs/router/graph-compiler.md
# ==========================================================================

---
title: Graph Compiler & Templates
description: Declarative YAML templates, platform tools, and the unified graph compiler architecture.
---

The **Graph Compiler** is the engine that transforms declarative YAML templates into executable LangGraph state machines. Instead of writing imperative Python code to wire graph nodes, you describe the pipeline topology in YAML — the compiler handles node creation, edge wiring, security enforcement, and configuration merging.

## Why Templates?

Graphs are **configuration, not code**. Each node does one of four things:

| Node Type | What it does | Example |
|-----------|-------------|---------|
| `platform` | Calls an internal Router capability (LLM, retrieval, classification) | `router_classify`, `router_generate` |
| `tool` | Executes a federated tool on the consumer project side via BiDi gRPC | `federated:export_products`, `federated:store_news_results` |
| `llm` | Direct LLM invocation with prompt + model config | Custom classification prompt |
| `agent` | Agent node with tool access and autonomous reasoning | Multi-tool agent with toolkits |

By treating graphs as YAML configurations, we gain:
- **Reproducibility** — same template produces identical graph topology
- **Override safety** — consumer projects can tune config values without touching node code
- **Security by construction** — `frozen=True` + `extra="forbid"` Pydantic configs block runtime injection

## Built-in Templates

### `retrieval_augmented` (v1.0)

The universal memory-augmented generation pipeline. Handles both semantic vector retrieval (RAG) and exact SQL analytics through pluggable data sources.

```
__start__ → extract_query → detect_intent
                                ├── retrieve → suggest ──┐
                                ├── ground ──────────────→ reflect → __end__
                                ├── generate ────────────→ reflect → __end__
                                ├── plan → execute_sql → verify → visualize → reflect
                                └── no_results → __end__
```

**Key nodes:**
- `router_extract_query` — initialises state, extracts user query
- `router_detect_intent` — LLM-based intent classification with taxonomy enrichment
- `router_retrieve` — full RAG pipeline (vector search + reranking + graph facts)
- `router_generate` — multi-source prompt assembly with citation formatting
- `router_sql_plan` / `router_sql_execute` / `router_sql_verify` / `router_sql_visualize` — SQL analytics path

**Usage:** This is the default graph. In `contextunity.project.yaml`, set `router.graph.<id>.template: "yaml:retrieval_augmented"`. The template handles both RAG and SQL analytics paths via `detect_intent` routing.

### `gardener` (v1.0)

Product normalisation pipeline composing classification with federated domain tools.

```
__start__ → fetch_products → deterministic_pass → classify → write_results → __end__
```

- `fetch_products` (federated) — exports products from consumer project
- `deterministic_pass` (federated) — runs domain-specific normalisation rules locally
- `classify` (platform: `router_classify`) — LLM taxonomy classification
- `write_results` (federated) — writes normalised products back

Each node can use a different model. For example, `classify` can use a fast cheap model while the graph default stays premium:

```yaml
defaults:
  model: openai/gpt-4o              # graph default
nodes:
  - name: classify
    type: tool
    tool_binding: router_classify
    config:
      model: vertex/gemini-2.5-flash  # cheap, fast — good for classification
```

### `enricher` (v1.0)

Product enrichment pipeline with content generation and quality review.

```
__start__ → prepare → enrich → review → __end__
```

- `prepare` (federated) — exports product context from consumer
- `enrich` (platform: `router_generate_content`) — LLM content generation
- `review` (platform: `router_review_content`) — LLM quality review pass

### `rlm_bulk_matcher` (v1.0)

RLM-based bulk product matching using Recursive Language Models for massive context (50k+ items).

```
__start__ → rlm_process → __end__
```

- `rlm_process` (platform: `router_rlm_process`) — RLM REPL session for bulk matching
- Federated tools handle brand iteration, product export, and result upload on the consumer side

See [Massive Context Tools (RLM)](#massive-context-tools-rlm) below for details.

### `news_pipeline` (v1.0)

News processing pipeline with filtering, planning, and generation.

```
__start__ → harvest → filter → plan → generate → store → __end__
```

- `harvest` (federated) — fetches news from external sources
- `filter` (platform: `router_filter_content`) — LLM content filtering
- `plan` (platform: `router_plan_content`) — editorial planning
- `generate` (platform: `router_generate_content`) — article generation
- `store` (federated) — persists results to consumer project

## Platform Tools

Platform tools are the atomic LLM capabilities that templates compose. Each tool:
- Has a **Pydantic config schema** (`frozen=True`, `extra="forbid"`)
- Requires **`router:execute` token scope**
- Wraps all exceptions in **`PlatformServiceError`**
- Has **zero domain imports** — pure LLM capability

### Universal Content Tools

| Binding | Capability | Key Config |
|---------|-----------|-----------|
| `router_classify` | Taxonomy / intent classification | `taxonomy_key`, `confidence_threshold`, `response_format` |
| `router_generate_content` | Structured content generation | `language`, `max_tokens`, `response_format` |
| `router_review_content` | Quality review + correction | `strict_mode`, `language` |
| `router_filter_content` | Content filtering / validation | `criteria_key`, `pass_threshold` |
| `router_plan_content` | Editorial / batch planning | `strategy` (editorial, chronological, priority), `max_items` |
| `router_match_semantic` | Semantic similarity matching | `threshold`, `max_candidates` |
| `router_rlm_process` | Massive context RLM execution (50k+ items) | `rlm_model`, `rlm_environment`, `max_iterations`, `max_timeout` |

### RAG Pipeline Tools

| Binding | Capability |
|---------|-----------|
| `router_extract_query` | Query extraction + state initialisation |
| `router_detect_intent` | Intent classification with taxonomy enrichment |
| `router_retrieve` | Full RAG pipeline (vector + rerank + graph) |
| `router_ground` | Google Search grounding |
| `router_generate` | RAG response generation with citations |
| `router_reflect` | Self-evaluation and quality scoring |
| `router_suggest` | Search suggestions |
| `router_no_results` | Empathetic no-results response |

### SQL Analytics Tools

| Binding | Capability |
|---------|-----------|
| `router_sql_plan` | SQL generation from natural language |
| `router_sql_execute` | SQL execution with safety limits |
| `router_sql_verify` | Result verification |
| `router_sql_visualize` | Output formatting (table, chart, markdown) |

### Massive Context Tools (RLM)

[Recursive Language Models](https://arxiv.org/abs/2512.24601) are a **task-agnostic** inference paradigm that wraps any base LLM with a REPL environment. Instead of cramming 50k items into a context window, RLM stores them as Python variables and lets the model programmatically examine, filter, and recursively call itself.

`router_rlm_process` is the universal platform tool for this capability. It is **not** domain-specific — any project can use it for:
- **Product matching** — 50k supplier→10k site (how Commerce uses it today)
- **Taxonomy classification** — 1000+ category trees navigated via code
- **Bulk deduplication** — entity resolution across large datasets
- **Large-scale analysis** — any task where context degradation kills regular LLMs

**How Commerce uses RLM for matching:**

The commerce matcher (`rlm_bulk_matcher` graph) runs a brand-by-brand BiDi loop:
1. Fetch matchable brands via BiDi → consumer exports brand list
2. For each brand: fetch supplier + site products via BiDi (small payload per brand)
3. Call `router_rlm_process` with matching prompt + product data → RLM generates Python code to compare products, index by SKU/brand, and recursively resolve ambiguous cases
4. Upload results via BiDi → consumer persists matches

The architecture separates concerns cleanly:
- **`router_rlm_process`** (platform) — pure RLM execution, any task, any model
- **Commerce `rlm_bulk_match_node`** (domain) — BiDi orchestration, brand iteration, taxonomy/manual-match injection, result upload. This is the _domain logic_ that stays in the commerce extension.

**RLM model selection** uses the same hierarchy as regular models:
```yaml
graph:
  rlm_bulk_matcher:
    template: "yaml:rlm_bulk_matcher"
    overrides:
      iterate_brands:
        config:
          model: rlm/gpt-5-mini          # model for this platform node
          rlm_environment: docker        # isolated REPL
          max_iterations: 15
          max_timeout: 300
```

The `rlm/` prefix tells the model registry to wrap the base model (gpt-5-mini, claude-sonnet, gemini) with the RLM REPL layer. Any base model becomes RLM-capable.

#### Calling RLM: Direct Python API

Use this inside imperative graph nodes (like Commerce's `rlm_bulk_match_node`):

```python
from contextunity.router.modules.models import model_registry
from contextunity.router.modules.models.types import ModelRequest, TextPart

# Create RLM-wrapped model — "rlm/" prefix activates the REPL layer
model = model_registry.create_llm(
    "rlm/gpt-5-mini",            # any base model: gpt-5-mini, claude-sonnet, gemini-2.5-flash
    config=config,
    environment="docker",         # local | docker | modal | prime
    verbose=True,
)

# Key insight: data goes into custom_tools, NOT into the prompt.
# RLM stores these as Python variables the model can examine programmatically.
result = await model.generate(
    ModelRequest(
        system="You are a product matching expert. Write Python code to analyze and match products.",
        parts=[TextPart(text=matching_prompt)],
        temperature=0.3,
        max_output_tokens=50000,
    ),
    custom_tools={
        "supplier_products": supplier_list,      # 50k items — Python variable, not prompt text
        "site_products": site_list,              # 10k items — Python variable
        "taxonomies": taxonomy_dict,             # optional context
        "out_path": "/tmp/rlm_matches.json",     # output file for structured results
    },
)
# result.text contains the RLM's final output
# result.usage contains token consumption across all recursive calls
```

#### Calling RLM: YAML Template Node

Use `router_rlm_process` as a platform tool in a YAML template:

```yaml
# cortex/templates/bulk_classifier.yaml
name: bulk_classifier
version: "1.0"
description: >
  Classify 1000+ products against a deep taxonomy tree using RLM.

defaults:
  model: rlm/gemini-2.5-flash     # RLM wraps Gemini for recursive classification

nodes:
  - name: fetch_products
    type: tool
    tool_binding: federated:export_products_for_classification

  - name: classify
    type: tool
    tool_binding: router_rlm_process
    model: rlm/gpt-5-mini          # per-node override if needed
    config:
      rlm_environment: docker
      max_iterations: 15
      max_timeout: 300
      task_type: classification     # hint for prompt assembly

  - name: write_results
    type: tool
    tool_binding: federated:update_classified_products

edges:
  - from: __start__
    to: fetch_products
  - from: fetch_products
    to: classify
  - from: classify
    to: write_results
  - from: write_results
    to: __end__
```

#### Calling RLM: Multi-Graph Manifest

Register a dedicated RLM graph for the consumer project:

```yaml
# contextunity.project.yaml
router:
  # Optional: used when caller does not provide graph id
  default_graph: retrieval_augmented

  graph:
    rlm_bulk_matcher:
      template: "yaml:rlm_bulk_matcher"
      toolkits:
        - MatcherTools
      overrides:
        iterate_brands:
          config:
            model: rlm/gpt-5-mini
            rlm_environment: docker
            max_iterations: 15
```

Then trigger from the UI or API:
```python
# Consumer-side: triggers the registered RLM graph
await client.execute_agent(
    graph="rlm_bulk_matcher",
    payload={"dealer_code": "acme", "target_brand": "SALOMON"},
)
```

### Service Integration Tools

| Binding | Service | Capability |
|---------|---------|------------|
| `brain_search` | Brain | Vector search via Brain gRPC |
| `brain_memory_read` / `brain_memory_write` | Brain | Conversation memory |
| `shield_scan` | Shield | Input scanning for prompt injection |
| `worker_start_workflow` / `worker_execute_code` | Worker | Durable workflow execution / sandbox code |
| `zero_scan_pii` | Zero | PII detection and redaction |
| `language_tool_check` | Language | Grammar / spelling verification |
| `router_web_search` | Router | Web search grounding |

## Model Resolution

Models are resolved through a **3-level hierarchy** — the first non-empty value wins:

```
Per-node model  →  Graph defaults.model  →  Router CU_ROUTER_DEFAULT_LLM
```

### Level 1: Per-node `model`

Override the model for a specific node:

```yaml
nodes:
  - name: classify
    type: tool
    tool_binding: router_classify
    model: vertex/gemini-2.5-flash         # ← this node uses Gemini
```

### Level 2: Graph `defaults.model`

Default model for all nodes in the template that don't specify their own:

```yaml
defaults:
  model: openai/gpt-4o                    # ← default for all nodes
  temperature: 0.2
```

### Level 3: Router default

If neither the node nor the template specifies a model, the Router's global default is used:

```bash
export CU_ROUTER_DEFAULT_LLM="openai/gpt-5-mini"
```

### Practical example: Commerce multi-graph

```yaml
graph:
  gardener:
    template: "yaml:gardener"
    overrides:
      classify:
        config:
          model: vertex/gemini-2.5-flash      # fast + cheap for classification

  enricher:
    template: "yaml:enricher"
    overrides:
      enrich:
        config:
          model: openai/gpt-4o               # quality for content generation
      review:
        config:
          model: anthropic/claude-sonnet-4  # Claude is strong at review

  rlm_bulk_matcher:
    template: "yaml:rlm_bulk_matcher"
    overrides:
      iterate_brands:
        config:
          model: rlm/gpt-5-mini              # RLM wraps gpt-5-mini with REPL
```

Each graph selects the best model for its workload. Within a graph, individual nodes can override further. The consumer never touches Router configuration — everything is in the manifest.

### Secret resolution

Models that need API keys follow the same 3-level pattern with `model_secret_ref`:

```yaml
nodes:
  - name: process
    type: llm
    model: openai/gpt-4o
    model_secret_ref: CU_ROUTER_OPENAI_KEY    # env var holding the API key
```

When Shield is available, secrets are resolved via `PutSecret`/`GetSecret`. When unavailable, they fall back to the project's `os.environ`. See the [Security documentation](/router/security/) for details.

## Writing a Template

A template is a YAML file in `cortex/templates/`:

```yaml
name: my_pipeline
version: "1.0"
description: >
  My custom pipeline description.

defaults:
  model: openai/gpt-4o
  temperature: 0.2

nodes:
  - name: extract
    type: tool
    tool_binding: router_extract_query
    config:
      output_mode: direct

  - name: process
    type: tool
    tool_binding: router_classify
    config:
      output_mode: direct
      taxonomy_key: my_taxonomy
      response_format: json

  - name: export
    type: tool
    tool_binding: federated:my_export_tool
    config:
      output_mode: direct

edges:
  - from: __start__
    to: extract
  - from: extract
    to: process
  - from: process
    to: export
  - from: export
    to: __end__

config:
  max_retries: 2
  timeout: 120
```

### Conditional Edges

Use `condition_key` and `condition_map` for routing:

```yaml
edges:
  - from: detect_intent
    condition_key: intent_route
    condition_map:
      retrieve: retrieve
      sql_analytics: plan
      no_results: no_results
```

The node must set `state["intent_route"]` to one of the map keys. The compiler generates a LangGraph conditional edge function automatically.

### Consumer Overrides (Single Graph)

When a consumer project connects via `contextunity.project.yaml` with a single graph, it can override template config values:

```yaml
router:
  graph:
    main:
      template: "yaml:retrieval_augmented"
      overrides:
        detect_intent:
          config:
            temperature: 0.1
        generate:
          config:
            model: "anthropic/claude-sonnet-4"
```

Overrides are merged at compile time. The template's `frozen` config schemas validate the final merged result — unknown fields are rejected.

### Multi-Graph Manifest

Projects requiring multiple entry points (e.g., commerce with gardener, enricher, matcher, writer) declare multiple entries in the `graph` map:

```yaml
router:
  # Optional: used when caller does not provide graph id
  default_graph: retrieval_augmented
  toolkits:
    - GardenerTools
    - EnrichmentTools

  graph:
    gardener:
      template: "yaml:gardener"
      overrides:
        classify:
          config:
            model: "vertex/gemini-2.5-flash"

    enricher:
      template: "yaml:enricher"
      toolkits:
        - EnrichmentTools

    retrieval_augmented:
      template: "yaml:retrieval_augmented"
```

**Key properties:**

| Property | Meaning |
|:---------|:--------|
| `default_graph` | Optional fallback graph used when caller doesn't specify graph id |
| `graph.<name>.template` | YAML template to compile |
| `graph.<name>.overrides` | Per-graph config overrides (merged at compile time) |
| `graph.<name>.toolkits` | Toolkit classes whose `@federated_tool` handlers satisfy template federated nodes |
| `router.toolkits` | Default toolkits merged into every graph when not overridden |

**How it works:**

1. At registration, Router loads each graph's template and resolves `type: tool` + `federated:*` bindings against generated bundle tools from explicit graph bindings and toolkit handlers — **fail-fast on mismatch**
2. Each graph is compiled independently with its own overrides
3. Consumer calls `ExecuteAgent(graph="gardener")` or `ExecuteAgent(graph="enricher")` — Router resolves the pre-compiled graph by `(tenant_id, graph_name)`
4. `StreamDispatcher()` uses `default_graph` if configured

**Tool isolation:** Federated tools used by one graph's template are not implicitly available in another graph unless the same toolkit + template wiring applies. Each graph is compiled with its own topology and toolkit list.

**Project-authored graphs** omit `template` and `builtin` with explicit `type: llm`, `type: agent`, `type: tool`, or `type: tool`. Project tools use `tool_binding: federated:...`; internal platform tools use `type: tool` — see [Tool System](/router/tools/).

## Security Model

### SecureNode Wrapping

Every compiled node is wrapped via `make_secure_node()`:
1. **Token extraction** from state
2. **Scope verification** against the tool's `required_scopes`
3. **Token attenuation** — each node receives a scoped-down token with only the permissions it needs
4. **Execution** — the node runs with attenuated permissions
5. **Error boundary** — exceptions are caught and wrapped in typed errors

### Worker Callbacks and ExecuteNode (Isolated Execution)

Worker processes (such as Temporal workflows executing async batch operations) sometimes need to temporarily suspend execution, send a specific node configuration back to Router for contextual LLM processing, and wait for its completion. 
This is handled via the gRPC endpoint `ExecuteNode`.

To ensure callers cannot blindly execute any node they want out of context, the `ExecuteNode` architecture enforces an explicit allow-list:

1. **Manifest Exposure**: A graph manifest must explicitly define which nodes are safe for standalone invocation by specifying them in the `router_callbacks` list at the graph root level.
   ```yaml
   router:
     graph:
       gardener:
         template: yaml:gardener
         router_callbacks: ["classify"] # Only the 'classify' node can be called directly
   ```
2. **Access Security**: The client must supply an attenuated token bearing the `router:execute_node` scope and validating proper `tenant_id` bindings.

### Config Immutability

Template configs are validated through Pydantic models with:
- `frozen=True` — prevents runtime mutation
- `extra="forbid"` — rejects unknown fields (blocks injection attacks)
- Bounded fields (`ge`, `le`) — prevents resource exhaustion

### Compilation Safety

The compiler enforces:
- **Cycle detection** — DAG validation prevents infinite loops
- **Phantom node rejection** — edges cannot reference undefined nodes
- **Type validation** — only `platform`, `tool`, `agent`, and `llm` node types are accepted
- **Prefix validation** — tool bindings must start with a known service prefix

## File Layout

```
cortex/compiler/
├── builder.py              # build_from_template(), build_local_graph()
├── template_loader.py      # YAML parsing, Pydantic validation
├── platform_registry.py    # PlatformToolRegistry singleton
├── validation.py           # DAG validation, cycle detection
├── topology.py             # Edge auto-completion, tool ref parsing
├── node_factory.py         # Node compilation dispatch (type → executor)
├── state.py                # CustomGraphState TypedDict
├── config_resolver.py      # Model/config 3-level resolution
├── prompt_resolver.py      # prompt_ref → callable resolution
├── state_routing.py        # Conditional edge routing
├── memory_injection.py     # Brain memory injection per-node
├── trace_injection.py      # Observability callback injection
├── provenance.py           # Provenance tracking per-node
├── node_executors/         # Per-type node execution logic
│   ├── __init__.py         # Executor dispatch
│   ├── llm.py              # LLM node executor
│   ├── agent.py            # Agent node executor (tool loop)
│   ├── platform.py         # Platform tool executor
│   └── federated.py        # Federated tool executor
├── platform_tools/         # 22 individual modules (one per capability)
│   ├── __init__.py         # register_all_platform_tools() — wires 29 bindings
│   ├── extract.py          # router_extract_query
│   ├── intent.py           # router_detect_intent
│   ├── retrieve.py         # router_retrieve
│   ├── ground.py           # router_ground
│   ├── generate.py         # router_generate
│   ├── reflect.py          # router_reflect
│   ├── suggest.py          # router_suggest
│   ├── no_results.py       # router_no_results
│   ├── synthesizer.py      # router_sql_plan
│   ├── visualize.py        # router_sql_visualize
│   ├── formatter.py        # router_sql_format
│   ├── memory.py           # router_memory_*
│   ├── content.py          # 7 universal content tools
│   ├── rlm.py              # router_rlm_process
│   ├── language.py         # language_tool_check
│   ├── brain.py            # brain_search, brain_memory_*
│   ├── shield.py           # shield_scan
│   ├── worker.py           # worker_start_workflow, worker_execute_code
│   ├── zero.py             # zero_scan_pii
│   └── web_search.py       # router_web_search

cortex/templates/
├── retrieval_augmented.yaml
├── gardener.yaml
├── enricher.yaml
├── rlm_bulk_matcher.yaml
└── news_pipeline.yaml
```


# ==========================================================================
# FILE: docs/website/src/content/docs/router/models.md
# ==========================================================================

---
title: Model Registry & Providers
description: Unified LLM registry, multimodal interface, retry policies, cost budgets, fallback strategies, and provider details.
---

ContextRouter **never** instantiates LLM provider SDKs directly. All AI generation is routed through the unified **Model Registry**.

## Model Keys

Models are selected by registry key: `"<provider>/<name>"`

| Provider | Key Pattern | Modalities |
|----------|-------------|------------|
| **Vertex AI** | `vertex/gemini-2.5-flash` | Text + Image + Audio + Video |
| **OpenAI** | `openai/gpt-5-mini` | Text + Image + Audio (ASR) |
| **Anthropic** | `anthropic/claude-sonnet-4` | Text + Image |
| **Groq** | `groq/llama-3.3-70b-versatile` | Text + Image + Audio (ASR) |
| **Perplexity** | `perplexity/sonar` | Text |
| **OpenRouter** | `openrouter/openai/gpt-5.1` | Text + Image |
| **RLM** | `rlm/gpt-5-mini` | Text |
| **Local (Ollama)** | `local/llama3.1` | Text + Image |
| **Local (vLLM)** | `local-vllm/meta-llama/Llama-3.1-8B-Instruct` | Text + Image |
| **RunPod** | `runpod/custom-model` | Text + Image |
| **HuggingFace** | `hf/distilgpt2` | Task-dependent |
| **HF Hub** | `hf-hub/model-name` | Task-dependent |
| **OpenAI Batch** | `openai-batch/gpt-5-mini` | Text |

## Multimodal Interface

All providers share a unified multimodal contract:

```python
from contextunity.router.modules.models.types import ModelRequest, TextPart, ImagePart

# Text-only request
request = ModelRequest(
    parts=[TextPart(text="Hello, world!")],
    system="You are a helpful assistant",
    temperature=0.7,
)

# Multimodal request (text + image)
request = ModelRequest(
    parts=[
        TextPart(text="What's in this image?"),
        ImagePart(mime="image/jpeg", data_b64="...", uri="https://example.com/image.jpg"),
    ]
)
```

## Fallback System

### Strategies

| Strategy | Behavior | Streaming |
|----------|----------|-----------|
| `fallback` (sequential) | Try candidates in order | Same — never switch mid-stream |
| `parallel` | Run all concurrently, return first success | Falls back to sequential |
| `cost-priority` | Same as `fallback`; order cheapest → most expensive | Sequential |

### Error Handling

```python
# Quota exhaustion → immediate fallback (no retries)
except ModelQuotaExhaustedError:
    continue

# Rate limiting → fallback with delay
except ModelRateLimitError:
    continue
```

### Project vs Global Fallback

- **Project**: Specifies `fallback_keys` in `contextunity.project.yaml` manifest — per-node control
- **Global**: `CU_ROUTER_ALLOW_GLOBAL_FALLBACK=true` + `CU_ROUTER_FALLBACK_LLMS` — safety net

If a node exhausts its `fallback_keys` and no global fallback is configured, the request fails gracefully.

## Model Type Hierarchy

```
BaseModel (Identity: provider, model_name, model_key, _provider_info)
├── BaseLLM (Text generation: generate(), stream(), retry loop)
│   ├── OpenAILLM, AnthropicLLM, VertexLLM, GroqLLM, ...
│   └── FallbackModel (orchestrator: budget_usd, candidate sequencing)
└── BaseEmbeddings (Vector: embed_text(), embed_batch())
```

`BaseLLM` centralises:
- **Auto cost estimation** — calls `estimate_cost()` when provider returns `total_cost=None`
- **ProviderInfo auto-attach** — no per-provider boilerplate
- **Retry loop** — backoff, trigger classification, timeout budget

## Retry & Cost Governance

### Three-tier retry hierarchy

| Tier | Source | Example |
|------|--------|---------|
| **Global** | `policy.models.retry` | Default for all model types |
| **Per-type** | `policy.models.llm.retry` | Override for LLMs specifically |
| **Per-node** | `node.config.retry` | Highest priority, e.g. JSON-output nodes |

```yaml
policy:
  models:
    retry:
      max_attempts: 2
      backoff: exponential
      timeout_sec: 30
    llm:
      retry:
        retry_on: [rate_limit, timeout, network, response_format]
        max_attempts: 3

nodes:
  - name: planner
    config:
      output_format: "json"
      retry:
        max_attempts: 3
        retry_on: [rate_limit, timeout, network, response_format]
```

### Error taxonomy

| Error | Retryable | Fallbackable | Trigger key |
|-------|-----------|--------------|-------------|
| `ConnectionError` / 5xx | ✅ | ✅ | `network` |
| `ModelTimeoutError` | ✅ | ✅ | `timeout` |
| `ModelRateLimitError` | ✅ | ✅ | `rate_limit` |
| `ModelResponseFormatError` | ✅ (opt-in) | ✅ | `response_format` |
| `ModelQuotaExhaustedError` | ❌ | ✅ | — |
| `ModelBudgetExceededError` | ❌ | ❌ (hard stop) | — |

### Per-node cost budget

Set `budget_usd` in `ModelsPolicy` to cap total cost across **all model candidates** (primary + fallbacks + retries). Exceeding the budget triggers `ModelBudgetExceededError` — a hard stop with no fallback.

```yaml
policy:
  models:
    budget_usd: 0.50
    llm:
      default: openai/gpt-5-mini
      fallback: [vertex/gemini-2.5-flash]
```

### Retry vs Fallback flow

```
FallbackModel.generate(request, budget_usd=0.50)
  └── for each candidate:
        ├── model.generate(request, retry_policy=...)
        │     └── BaseLLM retry loop (backoff, trigger check)
        ├── success → track cumulative cost → check budget_usd
        ├── ModelBudgetExceededError → HARD STOP
        ├── catch ModelError → next candidate
        └── all exhausted → ModelExhaustedError
```

## Reasoning Models (gpt-5, o1, o3)

Reasoning models require special handling:

```python
# Use max_completion_tokens, not max_tokens
# Include extra budget for chain-of-thought reasoning
if is_reasoning_model:
    bind_kwargs["max_completion_tokens"] = 8000  # 4k reasoning + 4k response
    # Temperature must be 1 for reasoning model API
```

## RLM (Recursive Language Models)

RLM wraps any base LLM with recursive REPL capabilities. For processing **massive contexts** (50k+ items) where standard LLMs experience context degradation.

**Reference:** [arXiv:2512.24601](https://arxiv.org/abs/2512.24601) | [GitHub](https://github.com/alexzhang13/rlm)

**Key Benefits:**
- GPT-5-mini with RLM **outperforms GPT-5** on long-context tasks
- Context stored as Python variable, not in prompt  
- Model can `grep`, `filter`, `iterate`, and recursively analyze
- 60-70% cost reduction for bulk processing

```python
model = model_registry.create_llm(
    "rlm/gpt-5-mini",
    config=config,
    environment="docker",  # Isolated execution (recommended)
)
```

| Environment | Use Case | Safety |
|-------------|----------|--------|
| `local` | Development | Low (same process) |
| `docker` | Production | High (isolated container) |
| `modal` | Cloud scaling | High |

## Local Models

### vLLM (OpenAI-compatible)

```bash
python -m vllm.entrypoints.openai.api_server --model meta-llama/Llama-3.1-8B-Instruct --port 8000
```

Set `LOCAL_VLLM_BASE_URL=http://localhost:8000/v1`. Use `local-vllm/meta-llama/Llama-3.1-8B-Instruct`.

### Ollama

```bash
ollama serve && ollama pull llama3.1
```

Set `LOCAL_OLLAMA_BASE_URL=http://localhost:11434/v1`. Use `local/llama3.1`.

:::caution[Structured Output]
Local models (vLLM/Ollama) often struggle with strict JSON formatting for complex schemas. Use `vertex/gemini-2.5-flash-lite` or better for structured output tasks (intent detection, ingestion stages).
:::

## API Key Resolution

Router resolves keys via two-tier fallback:

| Priority | Source | Path |
|----------|--------|------|
| **1** | Shield | `{tenant}/api_keys/{provider}` |
| **2** | Router env | `OPENAI_API_KEY`, etc. |

:::note
Router **never stores** secrets in memory. Every key fetch is a direct Shield gRPC call.
:::


# ==========================================================================
# FILE: docs/website/src/content/docs/router/security.md
# ==========================================================================

---
title: Security & Token Architecture
description: SPOT pattern, registration security, SecureNode, and Shield integration in ContextRouter.
---

ContextRouter enforces multi-layer security for all inter-service communication. Identity is never carried in payloads — `ContextToken` is the exclusive source of truth.

## Token as Single Point of Truth (SPOT)

Identity fields are **never** in request payloads. `ContextToken` is the sole source:

| Field | Source | Used By |
|-------|--------|---------|
| `user_id` | `token.user_id` | Trace metadata, memory personalization |
| `tenant_id` | `token.allowed_tenants[0]` | Tenant isolation, cache keys, Brain queries |

`ExecuteDispatcherPayload` and `ExecuteAgentPayload` contain **only** execution context — messages, agent_id, config, platform. No `user_id`, `tenant_id`, or `permissions`.

```python
# Router resolves tenant from token, never from payload
def _resolve_tenant_id(token) -> str:
    if token and token.allowed_tenants:
        return token.allowed_tenants[0]
    return "default"
```

## Three-Layer Registration Security

When a project calls `RegisterTools`, three checks run **sequentially**:

| Layer | Check | Fails if... |
|-------|-------|-------------|
| **A: Tenant binding** | `project_id ∈ token.allowed_tenants` | Token doesn't include this project |
| **B: Permission** | `has_registration_access(perms, project_id)` | Missing `tools:register:{id}` permission |
| **C: Ownership** | `verify_project_owner(project_id, tenant)` | Project registered by different owner |

`DeregisterTools` also enforces Layers A+B and cleans up stored stream secrets.

## SecureTool Enforcement

Every tool is wrapped in `SecureTool` at registration time:

- `required_permission`: auto-generated as `tool:{name}` (e.g., `tool:execute_acme_sql`)
- `bound_tenant`: tool only executes for its owning project
- `_enforce_permission()` runs on **every** `_run()` / `_arun()` call
- `admin:all` bypasses tenant isolation (dashboard only)
- Fail-closed: no token → `PermissionError`

## SecureNode Execution Wrapper

Every LLM and tool node in a registered graph is wrapped via `make_secure_node()`:

1. **Capability Stripping** — attenuates `ContextToken` to minimum required scope
2. **Prompt Integrity Verification** — verifies prompt text against HMAC signature. Mismatch raises `TamperDetectedError` → `grpc.StatusCode.ABORTED`
3. **Provenance Injection** — records `node:{name}`, `shield:secrets:read:{path}`, and `prompt:{llm_name}:{version}` into execution provenance

## Shield Pre-LLM Guard

Before executing any LangGraph, user input is sent to Shield via gRPC `Scan` call:
- Scans for prompt injection, jailbreaks, and PII
- Uses **SPOT authentication**: end-user's token is propagated to Shield (not a generic service token)
- **Permission inheritance**: `router:execute` implicitly inherits `shield:check` via `contextunity.core.permissions.inheritance`
- Open Source: fails-open when `CU_SHIELD_GRPC_URL` is unset

## Stream Authentication

Bidirectional streams (tool executor pattern) authenticate via:
1. **Shield-verified auth tokens** (production)
2. **Per-registration one-time `stream_secret`** — consumed on first connect; reconnect requires re-registration
3. **Fail-closed rejection** (no valid credentials)

## Agent-Aware Token Minting

Router mints `ContextToken` per request using:
1. **Default permissions** from `SecurityPoliciesConfig`
2. **Agent max permissions** from contextunity.view (`AgentConfigCache`, TTL 5 min)
3. **Effective = intersection** of both

## Permission Profiles

| Profile | Permissions |
|---------|-------------|
| `rag_readonly` | `graph:rag`, `brain:read`, `memory:read` |
| `rag_full` | + `memory:write`, `trace:write` |
| `admin` | `admin:all` (superadmin) |

Graph permissions are **manifest-driven**: each project gets `graph:{template}` matching its manifest — never `graph:*`.

## Graph Access Control

RAG graphs check `has_graph_access(token.permissions, "rag")` before invocation. Graph-level denial raises `PermissionError` before execution.


# ==========================================================================
# FILE: docs/website/src/content/docs/router/tools.md
# ==========================================================================

---
title: Tool System
description: Platform tools, bi-directional tool execution, and the federated tool registry.
---

ContextRouter's tool system is built on two complementary patterns: **platform tools** for internal LLM capabilities, and **federated tools** for secure bi-directional execution on consumer projects.

## Platform Tools

Platform tools are atomic, domain-agnostic LLM capabilities registered in the `PlatformToolRegistry`. They are the building blocks that YAML graph templates compose into pipelines.

Each platform tool:
- Has a **Pydantic config schema** (`frozen=True`, `extra="forbid"`)
- Requires **`router:execute` token scope**
- Wraps exceptions in **`PlatformServiceError`**
- Has **zero domain imports** — pure LLM capability

### Registry Architecture

All 29 platform tool bindings are registered at startup via `register_all_platform_tools()`:

```python
# cortex/graphs/compiler/platform_tools/__init__.py
def register_all_platform_tools(registry: PlatformToolRegistry) -> None:
    """Wire all platform tool modules into the registry."""
    register_rag_tools(registry)          # 8 RAG pipeline tools
    register_sql_tools(registry)          # 4 SQL analytics tools
    register_router_content_tools(registry)  # 7 universal content tools
    register_rlm_tools(registry)          # 1 RLM processing tool
    register_language_tools(registry)     # 1 grammar/spelling tool
    register_brain_tools(registry)        # 3 Brain integration tools
    register_shield_tools(registry)       # 1 Shield scanning tool
    register_worker_tools(registry)       # 2 Worker workflow tools
    register_zero_tools(registry)         # 1 Zero privacy tool
```

### Tool Categories

See [Graph Compiler — Platform Tools](/router/graph-compiler/#platform-tools) for the complete binding reference.

## Federated Tools (Bi-Directional Execution)

In typical LLM applications, the orchestrator needs direct access to databases or APIs to execute tools. This creates a massive security liability — the central Mind would need credentials for every connected project (the Confused Deputy problem).

ContextRouter solves this with **Bi-Directional Tool Binding** via the `ToolExecutorStream`. External projects connect to Router which acts purely as a "Cognition Provider". When the LLM decides to run a tool like `export_products`, Router does *not* execute it. Instead, it streams the tool request back down the persistent connection to the client project. The client executes locally inside its own VPC, and streams the result back up to the LLM.

*See also: [ContextUnity Security Scope](/core/security-scope/), [BiDi Execution](/router/bidi-execution/)*

### How it works

```
Consumer Project                    Router (Cognition Provider)
     │                                    │
     │  RegisterManifest(yaml)           │
     │  ──────────────────────────────▶  │  Compile graphs + validate tools
     │                                    │
     │  ToolExecutorStream()             │
     │  ◀─────────────────────────────── │  Graph node needs federated tool
     │                                    │
     │  Execute locally (own DB/API)     │
     │  ──────────────────────────────▶  │  Return result to graph
     │                                    │
```

### Declaring Federated Tools in Manifest

Consumer projects do **not** declare a graph-level `federated_tools` map. Federated BiDi tools are discovered from:

1. **`toolkits:`** on the router or per-graph — toolkit classes register `@federated_tool` handlers.
2. **Template nodes** — YAML templates list `type: tool` nodes with `tool_binding: federated:<tool_name>`.
3. **Inline** graphs — each project tool node uses `type: tool` or inferred tool type with a namespaced binding, e.g. `tool_binding: federated:medical_sql`, with optional `meta` (`handler`, `source`, `toolkit`).

```yaml
router:
  toolkits:
    - GardenerTools
  graph:
    gardener:
      template: "yaml:gardener"
      config:
        taxonomy_version: "v2"
```

**Tool isolation**: Tools attached via a graph’s template + toolkits apply only to that compiled graph. Router derives the BiDi tool list from `federated:*` node bindings for registration.

### Implementing a Federated Tool

```python
from contextunity.core.sdk.tools import federated_tool

@federated_tool("export_products_for_normalization")
async def export_products_for_normalization(state: dict) -> dict:
    """Export products from the consumer's catalogue for normalisation."""
    products = await fetch_products_from_local_db(state.get("filters", {}))
    return {"products": products}
```

The `@federated_tool` decorator registers the handler in the project `ToolRegistry`. At `RegisterManifest` time, Router validates that every template `type: tool` node with `tool_binding: federated:*` is satisfied by generated bundle tools from explicit graph bindings or `toolkits`.

## Tool Registration Flow

```
1. Consumer sends RegisterManifest(yaml) via gRPC
2. Router parses manifest → loads template → validates:
   a. All `federated:*` tool bindings have handlers from explicit bindings or toolkits ✓
   b. All platform tool_bindings exist in PlatformToolRegistry ✓
   c. DAG is valid (no cycles, no phantom nodes) ✓
3. Graph compiled and cached by (tenant_id, graph_name)
4. Consumer opens ToolExecutorStream() — persistent BiDi connection
5. On ExecuteAgent(graph="gardener"):
   - Platform nodes execute locally in Router
   - Federated nodes stream requests to consumer via BiDi
6. Both kinds emit a unified `tool_result` trace event (`status`, `duration_ms`, `handler`, `source`, `toolkit`, `error`)
```


# ==========================================================================
# FILE: docs/website/src/content/docs/router/yaml-plugins.md
# ==========================================================================

---
title: Plugin System
description: Extending ContextRouter with declarative YAML plugins — custom tools, providers, connectors, and more.
---

ContextRouter uses a declarative plugin architecture to extend its capabilities without modifying core code. Plugins are self-contained directories with a `plugin.yaml` manifest and a Python entry point. The Router loads them at startup, mediating access through a capability-gated `PluginContext`.

## When to Use Plugins vs Manifests

ContextUnity has **two complementary extension mechanisms** with zero overlap:

| Need | Mechanism |
|:-----|:----------|
| New graph pipeline | → Project manifest YAML (`contextunity.project.yaml`) |
| New LLM provider | → **Plugin** with `providers` capability |
| New external tool | → **Plugin** with `tools` capability |
| New data source connector | → **Plugin** with `connectors` capability |
| New processing transformer | → **Plugin** with `transformers` capability |
| Custom graph topology | → inline graph (project-authored `nodes`/`edges`) or template `overrides:` in project manifest |
| Domain-specific graph (commerce, analytics) | → Manifest YAML owned by the project, **never** a plugin |

**Rule of thumb**: Manifests define *what graphs to run*. Plugins define *what capabilities the Router has*.

## Plugin Manifest (`plugin.yaml`)

Every plugin must include a `plugin.yaml` (or `plugin.yml`) manifest. The manifest is validated with Pydantic at load time — invalid manifests are rejected before any code runs.

```yaml
name: "my-custom-provider"
version: "1.0.0"
description: "Adds OpenRouter LLM provider to ContextRouter"
author: "Acme Corp"

# Version compatibility
requires:
  contextunity.router: ">=0.9.0"

# Declare which registries this plugin needs access to
capabilities:
  - providers

# Python file with on_load(ctx) hook
entry_point: "plugin.py"

# Set to false to disable without removing
enabled: true
```

### Manifest Fields

| Field | Required | Description |
|:------|:---------|:------------|
| `name` | ✅ | Lowercase identifier (`^[a-z0-9][a-z0-9._-]*$`), max 128 chars |
| `version` | ✅ | Semantic version (`x.y.z`) |
| `description` | — | Human-readable description |
| `author` | — | Plugin author |
| `requires` | — | Version constraints (e.g., `contextunity.router: ">=0.9.0"`) |
| `capabilities` | — | List of capability grants (see below) |
| `entry_point` | — | Python file name (default: `plugin.py`, no path separators) |
| `enabled` | — | Boolean, default `true` |

### Capabilities

Capabilities control what a plugin can register. A plugin that declares `capabilities: [tools]` can call `ctx.register_tool()` but **cannot** call `ctx.register_graph()` — the `PluginContext` enforces this at runtime with a `PermissionError`.

| Capability | Grants Access To | Use Case |
|:-----------|:----------------|:---------|
| `tools` | `ctx.register_tool(instance)` | Custom LLM function-calling tools |
| `graphs` | `ctx.register_graph(name, builder)` | Project graph state machines |
| `providers` | `ctx.register_provider(name, cls)` | New LLM provider backends |
| `connectors` | `ctx.register_connector(name, cls)` | Data source adapters |
| `transformers` | `ctx.register_transformer(name, cls)` | Processing stages (NER, classification, etc.) |

A plugin can request **multiple capabilities**:

```yaml
capabilities:
  - tools
  - connectors
```

## Writing a Plugin

### Directory Structure

```
my-plugin/
  plugin.yaml       # Manifest (required)
  plugin.py          # Entry point with on_load(ctx)
```

### Entry Point (`plugin.py`)

The entry point must expose an `on_load(ctx)` function. ContextRouter calls it during bootstrap, passing a `PluginContext` that mediates all registration.

```python
"""Custom weather tool plugin for ContextRouter."""

from contextunity.router.core.plugins import PluginContext


def on_load(ctx: PluginContext) -> None:
    """Called by Router at startup. Register capabilities here."""
    from langchain_core.tools import tool

    @tool
    def get_weather(city: str) -> str:
        """Get current weather for a city."""
        # Your implementation here
        return f"Weather in {city}: 22°C, sunny"

    ctx.register_tool(get_weather)
```

### Example: Custom LLM Provider

```yaml
# plugin.yaml
name: "custom-llm-provider"
version: "1.0.0"
description: "Adds a custom LLM provider"
capabilities:
  - providers
```

```python
# plugin.py
from contextunity.router.core.plugins import PluginContext


def on_load(ctx: PluginContext) -> None:
    """Register a custom LLM provider."""

    class MyProvider:
        """Custom provider that wraps a local model."""

        def create_llm(self, model_name: str, **kwargs):
            # Return a LangChain-compatible LLM instance
            ...

    ctx.register_provider("my-provider", MyProvider)
```

### Example: Custom Data Connector

```yaml
# plugin.yaml
name: "elasticsearch-connector"
version: "1.0.0"
capabilities:
  - connectors
```

```python
# plugin.py
from contextunity.router.core.plugins import PluginContext


def on_load(ctx: PluginContext) -> None:
    """Register an Elasticsearch data connector."""

    class ElasticsearchConnector:
        def fetch(self, query: str, **kwargs) -> list[dict]:
            # Query Elasticsearch and return results
            ...

    ctx.register_connector("elasticsearch", ElasticsearchConnector)
```

## Loading and Discovery

### Automatic Scanning

ContextRouter scans plugin directories listed in `settings.toml`:

```toml
[plugins]
paths = [
    "~/my-contextrouter-plugins",
    "./plugins"
]
```

During bootstrap, the Router:
1. Iterates subdirectories in each configured path.
2. Looks for `plugin.yaml` (or `plugin.yml`) in each subdirectory.
3. Validates the manifest schema via Pydantic (fail-closed on invalid).
4. Checks version compatibility against `requires`.
5. Creates a `PluginContext` scoped to the manifest's declared capabilities.
6. Imports `entry_point` and calls `on_load(ctx)`.

Plugins **without a manifest are skipped** — there is no legacy bare `.py` fallback.

### Programmatic Loading

You can also load plugins explicitly:

```python
from pathlib import Path
from contextunity.router.core.plugins import load_plugin

ctx = load_plugin(Path("./my-plugin"))
if ctx:
    print(ctx.summary())
    # {'name': 'my-plugin', 'version': '1.0.0',
    #  'capabilities': ['tools'], 'tools': ['get_weather'],
    #  'graphs': [], 'connectors': [], 'providers': [], 'transformers': []}
```

## Security Model

### Capability Isolation

Plugins operate within strict boundaries:

- **No ambient access** — plugins cannot import internal Router registries directly. All registration goes through `PluginContext` methods.
- **Capability enforcement** — attempting to register a tool without declaring `tools` in capabilities raises `PermissionError`.
- **No path traversal** — `entry_point` must be a plain `.py` filename (no `../`, no `/`).
- **Duplicate prevention** — loading the same plugin name twice returns the existing instance without re-executing `on_load`.

### What Plugins Cannot Do

- Access environment secrets directly (use Shield for secret management)
- Modify existing graphs registered by other plugins or manifests
- Register capabilities not declared in their manifest
- Execute arbitrary code in the Router process outside their `on_load` scope

## Introspection

List all loaded plugins and what they registered:

```python
from contextunity.router.core.plugins import get_loaded_plugins

for name, ctx in get_loaded_plugins().items():
    info = ctx.summary()
    print(f"{info['name']} v{info['version']}")
    print(f"  Capabilities: {info['capabilities']}")
    print(f"  Tools: {info['tools']}")
    print(f"  Providers: {info['providers']}")
    print(f"  Connectors: {info['connectors']}")
```

## Testing Plugins

Use `reset_plugins()` to clear the registry between tests:

```python
import pytest
from contextunity.router.core.plugins import (
    PluginContext,
    PluginManifest,
    PluginCapability,
    reset_plugins,
)


@pytest.fixture(autouse=True)
def _clean():
    reset_plugins()
    yield
    reset_plugins()


def test_my_plugin():
    manifest = PluginManifest(
        name="test-plugin",
        version="1.0.0",
        capabilities=[PluginCapability.TOOLS],
    )
    ctx = PluginContext(manifest, plugin_dir=Path("/tmp/test"))

    # Plugin code can register tools
    ctx.register_tool(my_tool_instance)

    # But NOT graphs (capability not granted)
    with pytest.raises(PermissionError):
        ctx.register_graph("test", lambda: None)
```


# ==========================================================================
# FILE: docs/website/src/content/docs/worker/agents.md
# ==========================================================================

---
title: Execution Engines & Jobs
description: Pluggable execution backends (Temporal, Huey) and built-in job orchestration.
---

ContextWorker uses pluggable execution engines and a job orchestration layer to run durable workflows, registered tools, and Router graph calls.

## Execution Engines

Worker supports multiple execution backends via the `engines/` package:

### TemporalEngine
Production-grade durable workflows using [Temporal.io](https://temporal.io/):

```python
from contextunity.worker.engines.temporal_engine import TemporalEngine

engine = TemporalEngine("localhost:7233")
```

`TemporalEngine` implements the `BaseEngine` methods used by `WorkerService`: `start_workflow()`, `get_task_status()`, and `register_schedules()`.

Temporal workflows survive process restarts, network failures, and server crashes with automatic state persistence and retry.

### HueyEngine
Lightweight task queue using [Huey](https://huey.readthedocs.io/) for simpler deployments:

```python
from contextunity.worker.engines.huey_engine import HueyEngine

engine = HueyEngine()
```

Both engines implement the `BaseEngine` protocol from `engines/base.py`. The active engine is selected via `WORKER_ENGINE`.

## Built-in Jobs

Worker includes several built-in job types in `jobs/`:

| Module | Purpose |
|--------|---------|
| `orchestrator.py` | Durable execution of registered tools and Router graphs |
| `retention.py` | Data retention policies and cleanup |

## Module Registry

Domain-specific plugins register their workflows and activities via the `WorkerRegistry`:

```python
from contextunity.worker.core.registry import WorkerRegistry

registry = WorkerRegistry()
registry.register(
    name="sync",
    queue="tenant-a-tasks",
    workflows=[SyncWorkflow],
    activities=[sync_records, persist_results],
)
```

Modules are discovered at startup and can be filtered via `--modules` flag.

:::note
Sub-agent execution (SubAgentExecutor, IsolationManager) lives in **contextunity.router** (`cortex/subagents/`), not in Worker. Worker provides the infrastructure for running workflows; Router orchestrates AI agent logic.
:::


# ==========================================================================
# FILE: docs/website/src/content/docs/worker/configuration.md
# ==========================================================================

---
title: Worker Configuration
description: Environment variables and settings for ContextWorker.
---

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `WORKER_PORT` | `50052` | gRPC server port |
| `TEMPORAL_HOST` | `localhost:7233` | Temporal server address |
| `TEMPORAL_NAMESPACE` | `default` | Temporal namespace |
| `CU_BRAIN_GRPC_URL` | `localhost:50051` | ContextBrain gRPC address |
| `WORKER_ENGINE` | `temporal` | Execution backend (`temporal` or `huey`) |
| `WORKER_MODULES` | `` | Extra worker module import paths |
| `WORKER_INSTANCE_NAME` | `default` | Service discovery instance name |
| `WORKER_TENANTS` | `` | Comma-separated tenant list for discovery |

## Running

```bash
# Mode 1: gRPC service (receives workflow triggers)
uv run python -m contextunity.worker

# Mode 2: Temporal worker (executes workflows)
uv run python -m contextunity.worker --temporal

# Mode 2 with specific modules
uv run python -m contextunity.worker --temporal --modules orchestrator
```

## Prerequisites

- [Temporal Server](https://temporal.io/) running locally or in the cloud
- ContextBrain service when your workflows depend on Brain-backed helpers

### Quick Temporal Setup

```bash
# Start Temporal dev server
temporal server start-dev

# Temporal UI available at http://localhost:8233
```


# ==========================================================================
# FILE: docs/website/src/content/docs/worker/schedules.md
# ==========================================================================

---
title: Schedules
description: Cron-based scheduled tasks management in ContextWorker.
---

ContextWorker manages recurring jobs via Temporal schedules in `schedules.py`.

## Schedule Management

```python
from contextunity.worker.schedules import ScheduleManager

manager = ScheduleManager(client)

# Create a schedule
await manager.create_schedule(
    schedule_id="harvest-daily",
    workflow_type="harvest",
    cron="0 6 * * *",  # Daily at 6 AM
    payload={"supplier_code": "camping-trade"},
)

# List active schedules
schedules = await manager.list_schedules()

# Pause/resume
await manager.pause_schedule("harvest-daily")
await manager.resume_schedule("harvest-daily")

# Delete
await manager.delete_schedule("harvest-daily")
```

## Common Schedule Patterns

| Schedule | Cron | Purpose |
|----------|------|---------|
| Harvest | `0 6 * * *` | Daily supplier data import |
| Enrichment | `0 */4 * * *` | Every 4 hours product enrichment |
| Brain Sync | `0 2 * * *` | Nightly product → Brain sync |
| Retention | `0 0 * * 0` | Weekly data cleanup |


# ==========================================================================
# FILE: docs/website/src/content/docs/worker/workflows.md
# ==========================================================================

---
title: Workflows & Activities
description: Temporal.io durable workflow patterns in ContextWorker.
---

ContextWorker uses [Temporal.io](https://temporal.io/) for durable workflow execution. Workflows survive process restarts, network failures, and server crashes.

## Dual-Mode Operation

Unlike stateless HTTP requests, background tasks (like downloading 100,000 product catalogs) can take hours and are subject to network drops or pod evictions. ContextWorker uses HashiCorp/Temporal to guarantee that if a worker dies, the workflow will resume exactly where it left off on another machine.

Worker runs in two distinct processes:

### 1. gRPC Service (default)
```bash
python -m contextunity.worker
```
Starts the gRPC `WorkerService` for receiving workflow triggers from other services.

### 2. Temporal Worker
```bash
# All discovered modules
python -m contextunity.worker --temporal

# Specific modules only
python -m contextunity.worker --temporal --modules harvest gardener
```
Starts Temporal workers that execute registered workflows and activities.

## gRPC Service

```protobuf
service WorkerService {
    rpc StartWorkflow(ContextUnit) returns (ContextUnit);
    rpc GetTaskStatus(ContextUnit) returns (ContextUnit);
    rpc ExecuteCode(ContextUnit) returns (ContextUnit);  // Planned
}
```

### StartWorkflow
Routes to appropriate Temporal workflow by `workflow_type`:

```python
from contextunity.core import ContextUnit

unit = ContextUnit(
    payload={
        "workflow_type": "harvest",
        "supplier_code": "camping-trade",
        "tenant_id": "my_project",
    },
    provenance=["commerce:trigger"],
)

response = stub.StartWorkflow(unit.to_protobuf(worker_pb2))
workflow_id = response.payload["workflow_id"]
```

### GetTaskStatus
Query workflow execution status by `workflow_id`.

## Module Registry

To keep the Worker codebase decoupled and clean, it uses a modular registry. You don't dump all your code into a massive `tasks.py` file. Instead, domain-specific plugins (like `commerce` or `medical`) register their temporal workflows and activities dynamically at boot.

```python
from contextunity.worker.core.registry import WorkerRegistry, ModuleConfig

# Commerce module registers its workflows
registry = WorkerRegistry()
registry.register(ModuleConfig(
    name="harvest",
    workflows=[HarvestWorkflow],
    activities=[fetch_products, transform_data, sync_to_brain],
))
```

Modules are discovered at startup and can be filtered via `--modules` flag.

## Workflow Pattern

![worker-workflows](../../../assets/diagrams/worker-workflows.svg)
