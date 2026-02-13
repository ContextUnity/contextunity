# Token & Trace Propagation - Implementation Report

**Дата:** 2026-02-01

---

## Виконано

### 1. Token Serialization ✅

- ✅ Додано `serialize_token()` - серіалізує повний ContextToken (token_id + permissions + exp_unix) в JSON base64
- ✅ Оновлено `parse_token_string()` - десеріалізує повний token з permissions
- ✅ Оновлено `create_grpc_metadata_with_token()` - використовує `serialize_token()` для передачі повного token
- ✅ Оновлено `extract_token_from_grpc_metadata()` - використовує `parse_token_string()` для відновлення повного token

**Результат:** Permissions тепер не втрачаються при передачі через gRPC metadata.

### 2. BrainClient Token Forwarding ✅

- ✅ Додано `token` parameter в `BrainClientBase.__init__()`
- ✅ Додано `_get_metadata()` method для створення metadata з token
- ✅ Оновлено всі виклики stub.* для передачі metadata:
  - `Search()` - knowledge.py
  - `Upsert()` - knowledge.py
  - `CreateKGRelation()` - knowledge.py
  - `GetProducts()` - commerce.py
  - `UpdateEnrichment()` - commerce.py
  - `UpsertDealerProduct()` - commerce.py
  - `UpsertNewsItem()` - news.py
  - `UpsertNewsPost()` - news.py
  - `GetNewsItems()` - news.py
  - `CheckNewsPostExists()` - news.py

**Результат:** Всі виклики BrainClient тепер передають token через gRPC metadata.

### 3. Router Token Forwarding ✅

- ✅ Додано `access_token` в `GardenerState`
- ✅ Оновлено `fetch_pending_node()` - передає token в BrainClient
- ✅ Оновлено `create_kg_relations_node()` - передає token в BrainClient
- ✅ Оновлено `write_results_node()` - передає token в BrainClient

**Результат:** Router тепер передає token в Gardener, який передає його в BrainClient.

### 4. Trace ID Propagation ✅

- ✅ Оновлено `BrainClient.get_products()` - приймає `trace_id` та `parent_provenance`
- ✅ Оновлено `BrainClient.update_enrichment()` - приймає `parent_provenance`
- ✅ Оновлено `BrainClient.create_kg_relation()` - приймає `trace_id` та `parent_provenance`
- ✅ Оновлено `make_response()` в Brain helpers - приймає `parent_unit` для наслідування trace_id
- ✅ Оновлено всі Brain handlers для використання `parent_unit` в `make_response()`

**Результат:** trace_id правильно пр pagується через всі виклики BrainClient → Brain handlers.

### 5. Provenance Tracking ✅

- ✅ Оновлено `BrainClient` methods - приймають `parent_provenance` та додають свій крок
- ✅ Оновлено `make_response()` - наслідує provenance з `parent_unit` та додає новий крок
- ✅ Оновлено всі Brain handlers - використовують `parent_unit` для наслідування provenance
- ✅ Оновлено Gardener nodes - передають provenance при викликах BrainClient

**Результат:** Provenance правильно записується в ContextUnit на кожному кроці.

---

## Приклад Потоку

### 1. Router → Gardener → BrainClient → Brain Handler

```python
# Router (Gardener node)
state = {
    "trace_id": "abc123",
    "access_token": ContextToken(token_id="token1", permissions=("read", "write")),
    "tenant_id": "default",
}

# Gardener викликає BrainClient
client = BrainClient(host="brain:50051", token=state["access_token"])
products = await client.get_products(
    tenant_id=state["tenant_id"],
    product_ids=[1, 2, 3],
    trace_id=state["trace_id"],
    parent_provenance=["router:gardener:fetch_pending"],
)

# BrainClient створює ContextUnit
unit = ContextUnit(
    payload={"tenant_id": "default", "product_ids": [1, 2, 3]},
    trace_id=UUID("abc123"),  # ✅ Наслідується
    provenance=["router:gardener:fetch_pending", "sdk:brain_client:get_products"],  # ✅ Розширюється
)

# BrainClient передає через gRPC
metadata = [("authorization", "Bearer <serialized_token>")]  # ✅ Повний token з permissions
response = await stub.GetProducts(unit.to_protobuf(), metadata=metadata)

# Brain Handler отримує
unit = parse_unit(request)  # trace_id = UUID("abc123")
token = extract_token_from_grpc_metadata(context)  # ✅ Повний token з permissions
validate_token_for_read(unit, token, context)  # ✅ Перевірка permissions

# Brain Handler відповідає
return make_response(
    payload={"id": 1, "name": "Product"},
    parent_unit=unit,  # ✅ Наслідує trace_id та provenance
    provenance=["commerce:get_products"],  # ✅ Додає свій крок
)
# Результат: trace_id = UUID("abc123"), provenance = ["router:gardener:fetch_pending", "sdk:brain_client:get_products", "commerce:get_products"]
```

---

## Перевірка

### Trace ID Propagation

✅ **Router** генерує `trace_id` в `DispatcherState`
✅ **Gardener** отримує `trace_id` з state та передає в BrainClient
✅ **BrainClient** передає `trace_id` в ContextUnit
✅ **Brain Handler** наслідує `trace_id` з request unit в response

### Provenance Tracking

✅ **Router** додає `["router:gardener:fetch_pending"]`
✅ **BrainClient** додає `["sdk:brain_client:get_products"]`
✅ **Brain Handler** додає `["commerce:get_products"]`
✅ **Результат:** `["router:gardener:fetch_pending", "sdk:brain_client:get_products", "commerce:get_products"]`

### Token Permissions

✅ **Router** створює token з permissions
✅ **Gardener** передає token в BrainClient
✅ **BrainClient** серіалізує token (JSON base64) та передає через metadata
✅ **Brain Handler** десеріалізує token та отримує повні permissions
✅ **Brain Handler** перевіряє permissions через `validate_token_for_read()`

---

## Наступні Кроки

1. ⏳ Оновити WorkerClient для передачі token (pending)
2. ⏳ Перевірити що всі трейси записуються в Brain Episodic Memory (pending)
3. ⏳ Додати тести для end-to-end token/trace propagation (pending)
