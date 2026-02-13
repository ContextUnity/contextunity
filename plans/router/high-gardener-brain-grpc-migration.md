# Gardener: Міграція на Brain gRPC Client

**Status:** READY
**Complexity:** HIGH
**Estimate:** 6-10 годин

## Опис

Агент Gardener (`cortex/graphs/commerce/gardener/nodes.py`) використовує прямий доступ до PostgreSQL через `psycopg`, обходячи архітектуру безпеки Brain. Необхідно замінити `DBClient` на `BrainClient` з contextcore.

## Проблема

```python
# Поточний код (nodes.py, рядки 22-138)
class DBClient:
    def __init__(self, db_url: str):
        self.db_url = db_url

    async def get_products_by_ids(self, product_ids: List[int]) -> List[Product]:
        async with await psycopg.AsyncConnection.connect(self.db_url) as conn:
            # ПРЯМЕ SQL!
            await cur.execute("SELECT ... FROM harvester_dealer_product ...")
```

## Чому це критично

1. **Обхід ContextToken** — запити не перевіряються на права доступу
2. **Обхід Tenant Isolation** — RLS (Row Level Security) не застосовується
3. **Відсутність Audit Trail** — дії не логуються в Shield
4. **Порушення Architecture** — Router не має звертатися до Commerce DB напряму

## Рішення

### Частина 1: Розширити Brain Proto

```protobuf
# contextcore/protos/brain.proto

service BrainService {
  // Існуючі методи...
  
  // Нові методи для Gardener
  rpc GetProductsForEnrichment(EnrichmentRequest) returns (stream DealerProduct);
  rpc UpdateProductEnrichment(EnrichmentUpdate) returns (ContextUnit);
  rpc CreateKGRelation(KGRelationRequest) returns (ContextUnit);
}

message EnrichmentRequest {
  string tenant_id = 1;
  repeated int64 product_ids = 2;
  int32 batch_size = 3;
}

message DealerProduct {
  int64 id = 1;
  string name = 2;
  string category = 3;
  string description = 4;
  string brand_name = 5;
  google.protobuf.Struct params = 6;
  google.protobuf.Struct enrichment = 7;
}

message EnrichmentUpdate {
  int64 product_id = 1;
  string tenant_id = 2;
  google.protobuf.Struct enrichment = 3;
  string trace_id = 4;
  string status = 5;
}

message KGRelationRequest {
  string tenant_id = 1;
  string source_type = 2;
  string source_id = 3;
  string relation = 4;
  string target_type = 5;
  string target_id = 6;
}
```

### Частина 2: Імплементувати в Brain Service

```python
# contextbrain/service.py

async def GetProductsForEnrichment(self, request, context):
    """Stream products for Gardener enrichment."""
    product_ids = list(request.product_ids)
    
    async for product in self.storage.get_products_by_ids(
        tenant_id=request.tenant_id,
        product_ids=product_ids,
    ):
        yield brain_pb2.DealerProduct(
            id=product.id,
            name=product.name,
            category=product.category,
            description=product.description,
            brand_name=product.brand_name,
            params=dict_to_struct(product.params),
            enrichment=dict_to_struct(product.enrichment),
        )

async def UpdateProductEnrichment(self, request, context):
    """Update product enrichment field."""
    await self.storage.update_product_enrichment(
        tenant_id=request.tenant_id,
        product_id=request.product_id,
        enrichment=struct_to_dict(request.enrichment),
        trace_id=request.trace_id,
        status=request.status,
    )
    return brain_pb2.ContextUnit(unit_id=str(request.product_id))

async def CreateKGRelation(self, request, context):
    """Create relation in knowledge_edges."""
    await self.storage.create_kg_relation(
        tenant_id=request.tenant_id,
        source_type=request.source_type,
        source_id=request.source_id,
        relation=request.relation,
        target_type=request.target_type,
        target_id=request.target_id,
    )
    return brain_pb2.ContextUnit()
```

### Частина 3: Розширити BrainClient SDK

```python
# contextcore/sdk.py

class BrainClient:
    # ... existing code ...
    
    async def get_products_for_enrichment(
        self, 
        tenant_id: str, 
        product_ids: list[int]
    ) -> list[dict]:
        """Get products for Gardener enrichment."""
        request = brain_pb2.EnrichmentRequest(
            tenant_id=tenant_id,
            product_ids=product_ids,
        )
        products = []
        async for product in self._stub.GetProductsForEnrichment(request):
            products.append({
                "id": product.id,
                "name": product.name,
                "category": product.category,
                "description": product.description,
                "brand_name": product.brand_name,
                "params": dict(product.params),
                "enrichment": dict(product.enrichment),
            })
        return products
    
    async def update_product_enrichment(
        self,
        tenant_id: str,
        product_id: int,
        enrichment: dict,
        trace_id: str,
        status: str = "enriching",
    ) -> None:
        """Update product enrichment."""
        request = brain_pb2.EnrichmentUpdate(
            tenant_id=tenant_id,
            product_id=product_id,
            enrichment=dict_to_struct(enrichment),
            trace_id=trace_id,
            status=status,
        )
        await self._stub.UpdateProductEnrichment(request)
    
    async def create_kg_relation(
        self,
        tenant_id: str,
        source_type: str,
        source_id: str,
        relation: str,
        target_type: str,
        target_id: str,
    ) -> None:
        """Create Knowledge Graph relation."""
        request = brain_pb2.KGRelationRequest(
            tenant_id=tenant_id,
            source_type=source_type,
            source_id=source_id,
            relation=relation,
            target_type=target_type,
            target_id=target_id,
        )
        await self._stub.CreateKGRelation(request)
```

### Частина 4: Замінити DBClient в Gardener

```python
# contextrouter/cortex/graphs/commerce/gardener/nodes.py

from contextcore import BrainClient

# Видалити клас DBClient повністю

async def fetch_pending_node(state: GardenerState) -> dict:
    from ....queue import get_enrichment_queue

    queue = get_enrichment_queue()
    product_ids = await queue.dequeue(
        tenant_id=state["tenant_id"],
        batch_size=state["batch_size"],
        batch_id=state["trace_id"],
    )

    if not product_ids:
        logger.info("No products in enrichment queue")
        return {"products": []}

    # Замінено DBClient на BrainClient
    client = BrainClient(host=state["brain_url"])
    products_data = await client.get_products_for_enrichment(
        tenant_id=state["tenant_id"],
        product_ids=product_ids,
    )
    
    products = [Product(**p) for p in products_data]
    logger.info(f"Fetched {len(products)} products via Brain gRPC")
    return {"products": products}


async def write_results_node(state: GardenerState) -> dict:
    start = time.time()
    client = BrainClient(host=state["brain_url"])  # Замість DBClient
    # ... решта логіки залишається ...
```

## State Changes

Додати `brain_url` до `GardenerState`:

```python
# contextrouter/cortex/graphs/commerce/gardener/state.py

class GardenerState(TypedDict):
    # existing...
    db_url: str  # DEPRECATED - remove after migration
    brain_url: str  # NEW
```

## Checklist

- [ ] Оновити `brain.proto` з новими messages/rpcs
- [ ] Перегенерувати `*_pb2.py` файли
- [ ] Імплементувати методи в `BrainService`
- [ ] Розширити `BrainClient` в contextcore
- [ ] Видалити `DBClient` з nodes.py
- [ ] Замінити всі виклики на BrainClient
- [ ] Оновити `GardenerState`
- [ ] Тестування
- [ ] Видалити `db_url` з конфігурації

## Тестування

1. Запустити Brain service
2. Запустити Router з Gardener
3. Enqueue продукт для збагачення
4. Перевірити що продукт оновлено через Brain (не пряме SQL)
5. Перевірити audit logs в Brain
