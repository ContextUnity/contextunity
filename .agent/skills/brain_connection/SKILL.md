# Brain gRPC Connection Skill

---
name: brain_connection
description: How to connect to ContextBrain via gRPC from any component
---

## Overview

Всі компоненти ContextUnity мають використовувати `BrainClient` з `contextcore` для доступу до Brain. Прямий доступ до БД заборонено!

## Prerequisites

1. `contextcore` встановлено як залежність
2. `CONTEXT_BRAIN_URL` встановлено (default: `localhost:50051`)
3. Brain service запущено

## Quick Start

```python
from contextcore import BrainClient

# Initialize client
client = BrainClient()  # Uses env vars
# OR explicit:
client = BrainClient(host="brain.example.com:50051", mode="grpc")

# Use in async context
async def main():
    products = await client.get_products(
        tenant_id="tenant_123",
        product_ids=[1, 2, 3],
    )
    print(products)
```

## Available Methods

### Memory & Search

```python
# Semantic search
results = await client.query_memory(unit)

# Upsert taxonomy
await client.upsert_taxonomy(unit)
```

### Commerce / Gardener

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

# Create KG relation
await client.create_kg_relation(
    tenant_id="tenant_123",
    source_type="product",
    source_id="123",
    relation="MADE_BY",
    target_type="brand",
    target_id="nike",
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
| `CONTEXT_BRAIN_URL` | `localhost:50051` | Brain gRPC endpoint |
| `CONTEXT_BRAIN_MODE` | `grpc` | Mode: `grpc` or `local` |
| `GRPC_TLS_ENABLED` | `false` | Enable TLS (planned) |

## Error Handling

```python
import grpc

try:
    products = await client.get_products(tenant_id, product_ids)
except grpc.RpcError as e:
    if e.code() == grpc.StatusCode.UNAVAILABLE:
        logger.error("Brain service unavailable")
    elif e.code() == grpc.StatusCode.DEADLINE_EXCEEDED:
        logger.error("Request timed out")
    else:
        raise
```

## Migrating from Direct DB

### Before (BAD ❌)

```python
import psycopg

async with psycopg.AsyncConnection.connect(db_url) as conn:
    await conn.execute("SELECT * FROM products WHERE id = %s", [product_id])
```

### After (GOOD ✅)

```python
from contextcore import BrainClient

client = BrainClient()
products = await client.get_products(tenant_id, [product_id])
```

## Why Use BrainClient?

1. **Security**: ContextToken validation for authorization
2. **Tenant Isolation**: RLS (Row Level Security) enforced
3. **Audit Trail**: All actions logged for compliance
4. **Abstraction**: DB schema changes don't break clients
5. **Performance**: Connection pooling managed centrally

## Regenerating Protos

After modifying `brain.proto`, regenerate Python files:

```bash
cd contextcore
python -m grpc_tools.protoc \
    -I protos \
    --python_out=src/contextcore \
    --grpc_python_out=src/contextcore \
    protos/brain.proto
```
