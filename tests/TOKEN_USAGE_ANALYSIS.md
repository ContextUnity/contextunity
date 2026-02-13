# Аналіз Використання ContextToken в Сервісах

**Дата:** 2026-02-01
**Статус:** 🔍 Аналіз

---

## Поточний Стан

### 1. Router (ContextRouter) ✅

**Де створюється:**
- `contextrouter/src/contextrouter/cortex/runners/chat.py:161-169`
- Використовує `TokenBuilder.mint_root()` з config permissions

```python
# Router створює токен для кожного запиту
if core_cfg.security.enabled:
    builder = TokenBuilder(enabled=True, private_key_path=core_cfg.security.private_key_path)
    token = builder.mint_root(
        user_ctx=user_ctx or {},
        permissions=(
            core_cfg.security.policies.read_permission,
            core_cfg.security.policies.write_permission,
        ),
        ttl_s=300.0,
    )
    input_state["access_token"] = token
```

**Як передається:**
- Токен зберігається в `input_state["access_token"]`
- Передається через LangGraph state до nodes
- ❌ **ПРОБЛЕМА:** Не передається через gRPC metadata при викликах Brain/Worker

---

### 2. Brain (ContextBrain) ✅ (щойно додано)

**Де валідується:**
- `contextbrain/src/contextbrain/service/helpers.py` - додано validation
- `extract_token_from_context()` - витягує з gRPC metadata
- `validate_token_for_read/write()` - валідує токен

**Як очікується:**
- Токен має бути в gRPC metadata:
  - `authorization: Bearer <token_id>`
  - або `x-context-token: <token_id>`

**Статус:**
- ✅ Validation додано
- ⚠️ **ПРОБЛЕМА:** BrainClient не передає токен через metadata

---

### 3. Worker (ContextWorker) ⚠️

**Де використовується:**
- `contextworker/src/contextworker/subagents/executor.py:33`
- Приймає `token: Optional[ContextToken]` як параметр
- Валідує через `_validate_security()`

**Як передається:**
- Через параметр функції (не через gRPC metadata)
- ❌ **ПРОБЛЕМА:** WorkerClient не передає токен через gRPC metadata

---

### 4. Commerce (ContextCommerce) ⚠️

**Де використовується:**
- `contextcommerce/src/core/auth.py:11` - `get_token_from_request()`
- Витягує з HTTP headers (не gRPC)

**Як передається:**
- Через HTTP `Authorization: Bearer <token>`
- Через Django session
- ❌ **ПРОБЛЕМА:** Не використовує gRPC, тільки HTTP

---

## Проблеми

### ❌ Проблема 1: Token не передається через gRPC metadata

**BrainClient:**
```python
# contextcore/src/contextcore/sdk/brain/base.py
# Немає підтримки передачі token через metadata
self.channel = grpc.aio.insecure_channel(self.host)
self._stub = brain_pb2_grpc.BrainServiceStub(self.channel)
# ❌ Немає metadata з token
```

**WorkerClient:**
```python
# contextcore/src/contextcore/sdk/worker_client.py
# Немає підтримки передачі token через metadata
self.channel = grpc.insecure_channel(self.host)
self._stub = worker_pb2_grpc.WorkerServiceStub(self.channel)
# ❌ Немає metadata з token
```

### ❌ Проблема 2: Неконсистентність між сервісами

| Сервіс | Створення Token | Передача Token | Валідація Token |
|--------|----------------|----------------|-----------------|
| **Router** | ✅ mint_root() | ❌ Не передає через gRPC | ❌ Немає |
| **Brain** | ❌ Не створює | ⚠️ Очікує в metadata | ✅ Валідує |
| **Worker** | ❌ Не створює | ❌ Не передає через gRPC | ✅ Валідує |
| **Commerce** | ❌ Не створює | ⚠️ HTTP only | ⚠️ Частково |

---

## Як Має Працювати (Архітектура)

### 1. Створення Token

**В Router (entry point):**
```python
from contextcore import TokenBuilder

builder = TokenBuilder(enabled=True, private_key_path=config.security.private_key_path)
token = builder.mint_root(
    user_ctx={"user_id": user_id, "tenant_id": tenant_id},
    permissions=("catalog:read", "product:write"),
    ttl_s=300.0,
)
```

### 2. Передача Token через gRPC

**В BrainClient/WorkerClient:**
```python
import grpc

# Додати token в metadata
metadata = []
if token:
    metadata.append(("authorization", f"Bearer {token.token_id}"))
    # або
    metadata.append(("x-context-token", token.token_id))

# Виклик з metadata
response = await stub.Method(request, metadata=metadata)
```

### 3. Валідація Token на Сервері

**В Brain/Worker handlers:**
```python
def extract_token_from_context(context):
    metadata = dict(context.invocation_metadata())
    token_str = metadata.get("authorization", "").replace("Bearer ", "")
    # Parse token_str to ContextToken
    return ContextToken(token_id=token_str, ...)

def validate_token(unit, token, context):
    if not token:
        context.abort(grpc.StatusCode.UNAUTHENTICATED, "Missing token")
    # Validate permissions
    access.verify_unit_read(unit, token)
```

---

## Рішення

### Крок 1: Додати Token Support в BrainClient ✅ (в процесі)

```python
# contextcore/src/contextcore/sdk/brain/base.py
class BrainClientBase:
    def __init__(self, host: str | None = None, mode: str | None = None, token: ContextToken | None = None):
        self.token = token
        # ...
    
    def _get_metadata(self) -> list[tuple[str, str]]:
        """Get gRPC metadata with token."""
        metadata = []
        if self.token:
            metadata.append(("authorization", f"Bearer {self.token.token_id}"))
        return metadata
```

### Крок 2: Додати Token Support в WorkerClient

```python
# contextcore/src/contextcore/sdk/worker_client.py
class WorkerClient:
    def __init__(self, host: str | None = None, token: ContextToken | None = None):
        self.token = token
        # ...
    
    def _get_metadata(self) -> list[tuple[str, str]]:
        """Get gRPC metadata with token."""
        metadata = []
        if self.token:
            metadata.append(("authorization", f"Bearer {self.token.token_id}"))
        return metadata
```

### Крок 3: Оновити Router для передачі Token

```python
# contextrouter/src/contextrouter/cortex/graphs/commerce/gardener/nodes.py
async def fetch_pending_node(state: GardenerState) -> dict:
    from contextcore import BrainClient
    
    # Отримати token з state
    token = state.get("access_token")
    
    brain_url = state.get("brain_url") or "localhost:50051"
    client = BrainClient(host=brain_url, mode="grpc", token=token)  # ✅ Передати token
    
    products_data = await client.get_products(...)
```

---

## Checklist

- [ ] Додати token parameter в BrainClientBase
- [ ] Додати _get_metadata() в BrainClientBase
- [ ] Оновити всі виклики stub.* для передачі metadata
- [ ] Додати token parameter в WorkerClient
- [ ] Оновити Router для передачі token в BrainClient/WorkerClient
- [ ] Протестувати token forwarding end-to-end
- [ ] Оновити документацію

---

## Висновок

**Поточний стан:**
- ✅ Token створюється в Router
- ✅ Token валідується в Brain/Worker
- ❌ Token **НЕ передається** через gRPC metadata

**Потрібно:**
- Додати підтримку token в BrainClient/WorkerClient
- Оновити Router для передачі token
- Протестувати end-to-end flow

**Пріоритет:** 🔴 Високий (для security compliance)
