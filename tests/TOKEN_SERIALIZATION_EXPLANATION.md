# Пояснення: ContextToken vs Token Serialization

**Дата:** 2026-02-01

---

## Концепція

### ContextToken = Аналог Biscuit ✅

**ContextToken** - це вже capability-based token (як Biscuit):
```python
@dataclass(frozen=True)
class ContextToken:
    token_id: str              # Унікальний ID
    permissions: tuple[str, ...]  # Capabilities (як Biscuit facts)
    exp_unix: float | None     # Expiration
```

**Це внутрішній Python формат** - не можна передати через мережу напряму.

---

## Проблема: Серіалізація

### Зараз (Поточний Стан):

```python
# 1. Створюємо ContextToken (всередині Python)
token = ContextToken(
    token_id="abc123",
    permissions=("catalog:read", "product:write"),
    exp_unix=1234567890.0
)

# 2. Передаємо через gRPC metadata
metadata = [("authorization", f"Bearer {token.token_id}")]
# ❌ ПРОБЛЕМА: Передаємо тільки token_id, permissions втрачаються!
```

**Результат:**
- На сервері отримуємо тільки `token_id="abc123"`
- Permissions = `()` (порожній tuple)
- Expiration = `None`

### Чому це проблема?

1. **Permissions втрачаються** - сервер не знає які права у токена
2. **Expiration втрачається** - сервер не може перевірити термін дії
3. **Потрібен lookup** - сервер має шукати permissions в БД по token_id

---

## Рішення: Серіалізація ContextToken

### Варіант 1: JSON Serialization (Простий)

```python
# Серіалізація
token_json = json.dumps({
    "token_id": token.token_id,
    "permissions": list(token.permissions),
    "exp_unix": token.exp_unix,
})
# Передаємо: "Bearer <base64(token_json)>"

# Десеріалізація
def parse_token_string(token_str: str) -> ContextToken:
    data = json.loads(base64.b64decode(token_str))
    return ContextToken(
        token_id=data["token_id"],
        permissions=tuple(data["permissions"]),
        exp_unix=data.get("exp_unix"),
    )
```

### Варіант 2: JWT (Стандартний)

```python
# Серіалізація
import jwt
token_jwt = jwt.encode({
    "token_id": token.token_id,
    "permissions": list(token.permissions),
    "exp": token.exp_unix,
}, private_key, algorithm="RS256")
# Передаємо: "Bearer <token_jwt>"

# Десеріалізація
def parse_token_string(token_str: str) -> ContextToken:
    payload = jwt.decode(token_str, public_key, algorithms=["RS256"])
    return ContextToken(
        token_id=payload["token_id"],
        permissions=tuple(payload["permissions"]),
        exp_unix=payload.get("exp"),
    )
```

### Варіант 3: Biscuit (Найближчий до ContextToken)

```python
# Серіалізація (використовуючи biscuit-py)
from biscuit import BiscuitBuilder

builder = BiscuitBuilder(private_key)
for perm in token.permissions:
    builder.add_authority_fact(f'right("{perm}")')
biscuit = builder.build()
token_biscuit = biscuit.to_base64()
# Передаємо: "Bearer <token_biscuit>"

# Десеріалізація
def parse_token_string(token_str: str) -> ContextToken:
    biscuit = Biscuit.from_base64(token_str, public_key)
    # Extract permissions from biscuit facts
    permissions = extract_permissions_from_biscuit(biscuit)
    return ContextToken(
        token_id=biscuit.id,
        permissions=permissions,
        exp_unix=None,  # Biscuit має власну expiration логіку
    )
```

---

## Що Має Робити `parse_token_string()`

### Поточна Реалізація (Неповна):

```python
def parse_token_string(token_str: str) -> Optional[ContextToken]:
    # ❌ Зараз: просто повертає token_id
    return ContextToken(token_id=token_str, permissions=())
```

### Майбутня Реалізація:

```python
def parse_token_string(token_str: str) -> Optional[ContextToken]:
    """Parse serialized token string back to ContextToken.
    
    Підтримує формати:
    1. Plain token_id (legacy) - "abc123"
    2. JSON (base64) - "eyJ0b2tlbl9pZCI6ImFiYzEyMyIsInBlcm1pc3Npb25zIjpbImNhdGFsb2c6cmVhZCJdfQ=="
    3. JWT - "eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9..."
    4. Biscuit - "En8KGAEGBgi..."
    """
    if not token_str:
        return None
    
    # Try JWT format
    if token_str.count('.') == 2:  # JWT has 3 parts
        return _parse_jwt(token_str)
    
    # Try Biscuit format (starts with specific prefix)
    if token_str.startswith('En8K'):  # Biscuit base64 prefix
        return _parse_biscuit(token_str)
    
    # Try JSON (base64)
    try:
        decoded = base64.b64decode(token_str)
        data = json.loads(decoded)
        return ContextToken(
            token_id=data["token_id"],
            permissions=tuple(data["permissions"]),
            exp_unix=data.get("exp_unix"),
        )
    except:
        pass
    
    # Fallback: plain token_id (legacy)
    return ContextToken(token_id=token_str, permissions=())
```

---

## Висновок

### ContextToken = Biscuit (концептуально) ✅

**Але:**
- **ContextToken** - це Python dataclass (внутрішній формат)
- **Token string** - це серіалізований формат для передачі через мережу
- **parse_token_string()** - конвертує string → ContextToken

### Проблема Зараз:

```python
# ❌ Втрачаємо permissions при передачі
token = ContextToken(token_id="abc", permissions=("read", "write"))
metadata = [("authorization", f"Bearer {token.token_id}")]  # Тільки "abc"
# На сервері: ContextToken(token_id="abc", permissions=())  # Permissions втрачені!
```

### Рішення:

```python
# ✅ Серіалізуємо повний токен
token = ContextToken(token_id="abc", permissions=("read", "write"))
token_str = serialize_token(token)  # JSON/JWT/Biscuit
metadata = [("authorization", f"Bearer {token_str}")]

# На сервері: parse_token_string() відновлює повний ContextToken
token = parse_token_string(token_str)
# ContextToken(token_id="abc", permissions=("read", "write"))  # ✅ Всі дані!
```

---

## Рекомендація

**Для початку:** JSON serialization (простий, достатній)
**Для production:** JWT або Biscuit (стандартні, підписані)

**parse_token_string()** має:
1. Розпізнавати формат (JWT/Biscuit/JSON/plain)
2. Десеріалізувати в ContextToken з повними permissions
3. Валідувати підпис (для JWT/Biscuit)
