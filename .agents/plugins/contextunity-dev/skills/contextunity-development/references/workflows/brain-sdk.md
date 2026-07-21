# gRPC Brain Client SDK Workflow Guide

This guide describes how to connect to `ContextBrain` via gRPC from any component.

## Overview

All ContextUnity components use `BrainClient` from `contextunity.core` to access Brain. **Direct DB access is forbidden!**

## Prerequisites

1. `contextunity.core` installed as dependency (or `ai` optional extra for projects)
2. `CU_BRAIN_GRPC_URL` set (default: `localhost:50051`)
3. Brain service running

## Quick Start

```python
from contextunity.core import BrainClient

# Initialize client — reads CU_BRAIN_GRPC_URL + GRPC_TLS_ENABLED from env
client = BrainClient()

# OR explicit host:
client = BrainClient(host="brain.example.com:50051")

# Async usage:
async def example():
    results = await client.search_cells(
        tenant_id="my_tenant",
        query_text="find me something",
        limit=10,
    )
```

## Full API Reference

### Knowledge (canonical search + explicit ingestion)
```python
from contextunity.core.sdk.models import CellSearchResult

# Canonical semantic/hybrid BrainCell search
results: list[CellSearchResult] = await client.search_cells(
    tenant_id="tenant_123",
    query_text="query string",
    limit=10,
    source_types=["documentation"],  # optional filter
)

# Generic document enrichment and ingestion
cell_id: str = await client.ingest_document(
    tenant_id="tenant_123",
    content="text content",
    source_type="documentation",
    metadata={"source": "my_project", "url": "..."},
)

# Knowledge graph search
nodes = await client.graph_search(
    tenant_id="tenant_123",
    query_text="...",
    depth=2,
    limit=10,
)

# Create KG relation
await client.create_kg_relation(
    tenant_id="tenant_123",
    source_type="product",
    source_id="123",
    relation="MADE_BY",
    target_type="brand",
    target_id="nike",
)
```

### Memory (episodes + user facts)
```python
# Add episodic event
await client.add_episode(
    tenant_id="tenant_123",
    user_id="u-001",
    agent_id="my-agent",
    event_type="user_query",
    content="what is X?",
    metadata={},
)

# Get recent episodes
episodes = await client.get_recent_episodes(
    tenant_id="tenant_123",
    user_id="u-001",
    limit=10,
)

# Upsert user fact
await client.upsert_fact(
    tenant_id="tenant_123",
    user_id="u-001",
    key="preferred_language",
    value="uk",
    confidence=0.9,
)

# Get user facts
facts = await client.get_user_facts(
    tenant_id="tenant_123",
    user_id="u-001",
)
```

### Traces (agent execution logging)
```python
from contextunity.core.sdk.clients.brain.traces import TraceEntry

await client.log_trace(
    tenant_id="tenant_123",
    trace_id="trace-abc",
    agent_id="my-agent",
    user_id="u-001",
    entries=[
        TraceEntry(step="planner", content="...", latency_ms=12.3),
        TraceEntry(step="tool:execute_sql", content="SELECT...", latency_ms=450.0),
    ],
)

traces = await client.get_traces(
    tenant_id="tenant_123",
    limit=20,
    agent_id="my-agent",  # optional filter
)
```

### Commerce (products + harvester)
```python
# Get products for enrichment
products = await client.get_products(
    tenant_id="tenant_123",
    product_ids=[1, 2, 3],
)

# Update enrichment
await client.update_enrichment(
    tenant_id="tenant_123",
    product_id=123,
    enrichment={"brand": "Nike", "category_path": "Clothing.Shoes"},
    trace_id="trace-abc",
    status="enriched",
)

# Upsert dealer product (Harvester)
await client.upsert_dealer_product(
    tenant_id="tenant_123",
    dealer_code="SUPPLIER_A",
    external_id="SKU-12345",
    data={"name": "Product Name", "price": 99.99},
    trace_id="trace-xyz",
)
```

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `CU_BRAIN_GRPC_URL` | `localhost:50051` | Brain gRPC endpoint |
| `GRPC_TLS_ENABLED` | `false` | Enable TLS (use `create_channel_sync()` — auto-detects) |

## Error Handling

```python
from contextunity.core.exceptions import ContextUnityError

try:
    results = await client.search_cells(tenant_id=tenant_id, query_text="...")
except ContextUnityError as error:
    # SDK failures have stable ContextUnity codes and redacted messages.
    logger.error("Brain request failed", extra={"error_code": error.code})
    raise
```

## ❌ Common Mistakes

| Mistake | Fix |
|---------|-----|
| Legacy generic memory-query helper | Use `client.search_cells(tenant_id=..., query_text=...)` |
| Legacy generic ingestion helper | Use `client.ingest_document(...)`; use `upsert_cell(...)` only for an explicit canonical cell |
| Direct DB via psycopg | **Forbidden** — always use BrainClient |
| `BrainClient(mode="local")` | Remove `mode=` — constructor only accepts `host=` |
| Missing `tenant_id` | All methods require explicit `tenant_id` — never use empty string |

## Why Use BrainClient?

1. **Security**: ContextToken validation, RLS enforced server-side
2. **Tenant Isolation**: All queries scoped to `tenant_id` via Brain RLS
3. **Audit Trail**: All actions logged for compliance
4. **TLS**: Automatic TLS negotiation via `GRPC_TLS_ENABLED`
5. **Mode Flexibility**: `grpc` (prod) or `local` (tests with real DB)

## Regenerating Protos

After modifying any `.proto` file:

```bash
cd packages/core
./compile_protos.sh
```
