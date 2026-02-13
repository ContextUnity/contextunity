# ContextToken в Контексті gRPC/ContextUnit

**Дата:** 2026-02-01

---

## Архітектура

### ContextUnit Protocol

```protobuf
message ContextUnit {
    string unit_id = 1;
    string trace_id = 2;
    google.protobuf.Struct payload = 5;  // Domain data
    SecurityScopes security = 9;          // Required permissions
    // ...
}

message SecurityScopes {
    repeated string read = 1;   // Required permissions for read
    repeated string write = 2;  // Required permissions for write
}
```

### ContextToken

```python
@dataclass(frozen=True)
class ContextToken:
    token_id: str              # Unique identifier
    permissions: tuple[str, ...]  # Capabilities (what token CAN do)
    exp_unix: float | None     # Expiration
```

---

## Як Це Працює Зараз

### 1. ContextUnit.security = Вимоги (Requirements)

```python
unit = ContextUnit(
    payload={"query": "..."},
    security=SecurityScopes(
        read=["catalog:read"],      # Потрібно мати "catalog:read"
        write=["product:write"]     # Потрібно мати "product:write"
    )
)
```

**Це означає:** "Щоб прочитати цей unit, потрібен token з permission `catalog:read`"

### 2. ContextToken.permissions = Можливості (Capabilities)

```python
token = ContextToken(
    token_id="abc123",
    permissions=("catalog:read", "product:write")  # Що token МОЖЕ робити
)
```

**Це означає:** "Цей token має права на `catalog:read` та `product:write`"

### 3. Валідація

```python
# Перевірка: чи token МОЖЕ читати unit?
if token.can_read(unit.security):
    # token.permissions містить хоча б один з unit.security.read
    # ✅ Доступ дозволено
else:
    # ❌ Доступ заборонено
```

---

## Проблема: Де Передається Token?

### Варіант 1: gRPC Metadata (Поточний Підхід)

```python
# Client
token = ContextToken(token_id="abc", permissions=("read", "write"))
metadata = [("authorization", f"Bearer {token.token_id}")]  # ❌ Тільки token_id
response = await stub.Search(unit.to_protobuf(), metadata=metadata)

# Server
token_str = metadata.get("authorization").replace("Bearer ", "")
token = ContextToken(token_id=token_str, permissions=())  # ❌ Permissions втрачені!
```

**Проблема:** Permissions втрачаються при передачі через metadata.

### Варіант 2: ContextUnit.payload (Альтернатива)

```python
# Client
token = ContextToken(token_id="abc", permissions=("read", "write"))
unit = ContextUnit(
    payload={
        "query": "...",
        "token_id": token.token_id,           # ✅ Token ID в payload
        "token_permissions": list(token.permissions),  # ✅ Permissions в payload
    },
    security=SecurityScopes(read=["read"])
)

# Server
token_id = unit.payload.get("token_id")
permissions = tuple(unit.payload.get("token_permissions", []))
token = ContextToken(token_id=token_id, permissions=permissions)  # ✅ Всі дані!
```

**Переваги:**
- ✅ Permissions не втрачаються
- ✅ Token передається разом з unit
- ✅ Все в одному протоколі (ContextUnit)

**Недоліки:**
- ⚠️ Token в payload (може бути логування)
- ⚠️ Потрібно очищати перед логуванням

### Варіант 3: ContextUnit.security + Metadata (Гібрид)

```python
# Client
token = ContextToken(token_id="abc", permissions=("read", "write"))
unit = ContextUnit(
    payload={"query": "..."},
    security=SecurityScopes(
        read=["read"],
        # Token permissions можна передати через security? Ні, це вимоги, не можливості
    )
)
metadata = [("authorization", serialize_token(token))]  # ✅ Повний token

# Server
token_str = extract_from_metadata("authorization")
token = parse_token_string(token_str)  # ✅ Відновлюємо повний token
```

**Переваги:**
- ✅ Token в metadata (не логується)
- ✅ Permissions не втрачаються (якщо серіалізувати)
- ✅ Розділення: unit = дані, metadata = авторизація

---

## Рекомендація: Гібридний Підхід

### 1. Token передається через gRPC Metadata

**Чому:**
- Metadata не логується автоматично
- Розділення concerns: unit = дані, metadata = авторизація
- Стандартний підхід для gRPC

### 2. Token серіалізується повністю

```python
# Серіалізація
def serialize_token(token: ContextToken) -> str:
    """Serialize ContextToken to string for transmission."""
    data = {
        "token_id": token.token_id,
        "permissions": list(token.permissions),
        "exp_unix": token.exp_unix,
    }
    return base64.b64encode(json.dumps(data).encode()).decode()

# Десеріалізація
def parse_token_string(token_str: str) -> ContextToken:
    """Parse serialized token string back to ContextToken."""
    data = json.loads(base64.b64decode(token_str))
    return ContextToken(
        token_id=data["token_id"],
        permissions=tuple(data["permissions"]),
        exp_unix=data.get("exp_unix"),
    )
```

### 3. ContextUnit.security = Вимоги

```python
unit = ContextUnit(
    payload={"query": "..."},
    security=SecurityScopes(
        read=["catalog:read"]  # Вимоги: потрібен token з "catalog:read"
    )
)
```

### 4. Валідація на Сервері

```python
async def Search(self, request, context):
    unit = parse_unit(request)
    token_str = extract_from_metadata(context, "authorization")
    token = parse_token_string(token_str)  # ✅ Повний token з permissions
    
    # Перевірка: чи token МОЖЕ читати unit?
    if not token.can_read(unit.security):
        context.abort(grpc.StatusCode.PERMISSION_DENIED, "Insufficient permissions")
    
    # Виконати операцію...
```

---

## Висновок

### ContextToken vs ContextUnit.security

| Аспект | ContextToken | ContextUnit.security |
|--------|--------------|---------------------|
| **Призначення** | Можливості (capabilities) | Вимоги (requirements) |
| **Де передається** | gRPC metadata | ContextUnit.security field |
| **Що містить** | permissions (що token МОЖЕ) | read/write (що ПОТРІБНО) |
| **Валідація** | `token.can_read(unit.security)` | Перевіряється проти token |

### Потік

```
1. Client створює ContextToken з permissions
2. Client серіалізує token → string
3. Client передає token через gRPC metadata
4. Client передає ContextUnit з security.scopes (вимоги)
5. Server витягує token з metadata
6. Server десеріалізує token → ContextToken
7. Server перевіряє: token.can_read(unit.security)
8. Server виконує операцію або відхиляє
```

### Проблема Зараз

- ❌ Token передається тільки token_id (permissions втрачаються)
- ❌ Server не може перевірити permissions
- ❌ Потрібен lookup в БД по token_id

### Рішення

- ✅ Серіалізувати повний ContextToken (JSON/base64)
- ✅ Передавати через gRPC metadata
- ✅ Десеріалізувати на сервері
- ✅ Валідувати permissions без БД lookup
