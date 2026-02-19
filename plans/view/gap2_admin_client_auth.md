# GAP-2: ContextView — Admin Client без автентифікації

**Статус:** ✅ ЗАКРИТО (2026-02-20)  
**Пріоритет:** High  
**Сервіс:** ContextView  

## Проблема

`contextunity/api/admin_client.py` відкривав gRPC з'єднання з Admin API без передачі `ContextToken` у metadata. Це означало що Brain не міг верифікувати хто надсилає запити — всі Admin виклики були анонімними.

### Що було помилково

```python
# ❌ БУЛО
class AdminClient:
    def __init__(self, endpoint: str, mode: str = "grpc"):
        ...
    
    async def _ensure_connected(self):
        # Без токена, без TLS-aware channel
        self._channel = grpc.aio.insecure_channel(self.endpoint)
    
    async def get_service_health(self):
        await self._ensure_connected()
        response = await self._stub.GetServiceHealth(unit.to_protobuf())  # без metadata
```

Додатково в `tasks.py` і `notification_handler.py` AdminClient створювався без токена:
```python
admin = AdminClient(endpoint=..., mode="grpc")
```

## Рішення (реалізовано)

### 1. `contextunity/api/admin_client.py`
- Замінено `grpc.aio.insecure_channel` → `create_channel()` (TLS-aware через `GRPC_TLS_ENABLED`)
- Додано `token=None` параметр в `__init__`
- Додано `_metadata()` хелпер що генерує gRPC metadata з токеном
- Всі 25 RPC викликів оновлені: `stub.Xxx(unit.to_protobuf(), metadata=self._metadata())`

### 2. `contextunity/api/admin_token.py` (новий файл)
Сервісний токен за зразком `Worker/brain_token.py`:
```python
@lru_cache(maxsize=1)
def get_view_admin_token() -> ContextToken:
    return ContextToken(
        token_id="view-admin-service",
        permissions=(
            Permissions.BRAIN_READ,
            Permissions.TRACE_READ,
            Permissions.ADMIN_READ,
        ),
    )
```

### 3. Місця виклику оновлені
- `contextunity/tasks.py` — обидва `AdminClient()` отримали `token=get_view_admin_token()`
- `contextunity/monitoring/notification_handler.py` — те саме

## Зв'язок з Security Model

Three-Layer:
- **Layer A** (`allowed_tenants`): View токен не обмежений тенантами (адмін-рівень)
- **Layer B** (`permissions`): `brain:read`, `trace:read`, `admin:read` — тільки read
- **Layer C**: не застосовується (Brain, не Router)

## Змінені файли

| Файл | Зміна |
|------|-------|
| `services/contextview/src/contextunity/api/admin_client.py` | TLS-aware channel + token metadata |
| `services/contextview/src/contextunity/api/admin_token.py` | Новий: сервісний токен для View |
| `services/contextview/src/contextunity/tasks.py` | Передача токена |
| `services/contextview/src/contextunity/monitoring/notification_handler.py` | Передача токена |
