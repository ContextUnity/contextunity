# Централізовані Token Utilities в ContextCore

**Статус:** ✅ Створено
**Дата:** 2026-02-01

---

## Що Створено

### 1. Централізований Модуль `contextcore.token_utils` ✅

**Файл:** `contextcore/src/contextcore/token_utils.py`

**Функції:**

#### gRPC Utilities:
- `extract_token_from_grpc_metadata(context)` - витягує token з gRPC metadata
- `create_grpc_metadata_with_token(token, ...)` - створює metadata з token

#### HTTP Utilities:
- `extract_token_from_http_request(request)` - витягує token з HTTP request (Django/FastAPI)
- `create_http_headers_with_token(token, ...)` - створює HTTP headers з token

#### SDK Utilities:
- `TokenMetadataInterceptor` - gRPC interceptor для автоматичної передачі token

#### Parsing:
- `parse_token_string(token_str)` - парсить token string (майбутнє: JWT/Biscuit)

---

## Як Використовувати

### В gRPC Handlers (Brain, Worker):

```python
from contextcore import extract_token_from_grpc_metadata

async def MyMethod(self, request, context):
    token = extract_token_from_grpc_metadata(context)
    if not token:
        context.abort(grpc.StatusCode.UNAUTHENTICATED, "Missing token")
    # Використовувати token...
```

### В gRPC Clients (BrainClient, WorkerClient):

```python
from contextcore import create_grpc_metadata_with_token

metadata = create_grpc_metadata_with_token(token)
response = await stub.Method(request, metadata=metadata)
```

### В HTTP Views (Commerce):

```python
from contextcore import extract_token_from_http_request

def my_view(request):
    token = extract_token_from_http_request(request)
    if not token:
        return HttpResponse("Unauthorized", status=401)
    # Використовувати token...
```

### В HTTP Clients:

```python
from contextcore import create_http_headers_with_token

headers = create_http_headers_with_token(token)
response = requests.get(url, headers=headers)
```

---

## Міграція Сервісів

### ✅ Brain (ContextBrain)

**Було:**
```python
# contextbrain/service/helpers.py
def extract_token_from_context(context):
    # Локальна реалізація
    ...
```

**Стало:**
```python
# contextbrain/service/helpers.py
from contextcore import extract_token_from_grpc_metadata

# Re-export для backward compatibility
extract_token_from_context = extract_token_from_grpc_metadata
```

### ✅ Commerce (ContextCommerce)

**Було:**
```python
# contextcommerce/core/auth.py
def get_token_from_request(request):
    # Локальна реалізація
    ...
```

**Стало:**
```python
# contextcommerce/core/auth.py
from contextcore import extract_token_from_http_request

# Re-export для backward compatibility
def get_token_from_request(request):
    return extract_token_from_http_request(request)
```

### ⏳ Router (ContextRouter)

**Потрібно:**
- Використовувати `create_grpc_metadata_with_token()` при викликах BrainClient/WorkerClient

### ⏳ Worker (ContextWorker)

**Потрібно:**
- Використовувати `extract_token_from_grpc_metadata()` в handlers
- Використовувати `create_grpc_metadata_with_token()` в clients

---

## Переваги

1. **Єдиний джерело правди** - вся логіка в `contextcore`
2. **Консистентність** - однаковий підхід у всіх сервісах
3. **Легке тестування** - централізовані утиліти легко тестувати
4. **Майбутнє** - легко додати JWT/Biscuit parsing в одному місці
5. **Backward compatibility** - старі функції працюють через re-export

---

## Наступні Кроки

1. ✅ Створити `token_utils.py` в contextcore
2. ✅ Експортувати з `contextcore/__init__.py`
3. ✅ Мігрувати Brain на нові утиліти
4. ✅ Мігрувати Commerce на нові утиліти
5. ⏳ Оновити BrainClient для використання `create_grpc_metadata_with_token()`
6. ⏳ Оновити WorkerClient для використання `create_grpc_metadata_with_token()`
7. ⏳ Оновити Router для передачі token через metadata
8. ⏳ Додати JWT/Biscuit parsing в `parse_token_string()`

---

## Константи

```python
# gRPC metadata keys
GRPC_AUTH_HEADER = "authorization"
GRPC_TOKEN_HEADER = "x-context-token"

# HTTP header keys
HTTP_AUTH_HEADER = "HTTP_AUTHORIZATION"
HTTP_TOKEN_HEADER = "X-Context-Token"
```

---

## Приклади Використання

### Приклад 1: gRPC Handler

```python
from contextcore import extract_token_from_grpc_metadata
from contextbrain.core.tokens import AccessManager

async def Search(self, request, context):
    unit = parse_unit(request)
    token = extract_token_from_grpc_metadata(context)
    
    if not token:
        context.abort(grpc.StatusCode.UNAUTHENTICATED, "Missing token")
    
    access = AccessManager.from_core_config()
    access.verify_unit_read(unit, token)
    
    # Виконати операцію...
```

### Приклад 2: gRPC Client

```python
from contextcore import BrainClient, create_grpc_metadata_with_token

client = BrainClient(host="brain:50051")
token = state.get("access_token")

# Створити metadata з token
metadata = create_grpc_metadata_with_token(token)

# Виклик з metadata
response = await client._stub.Search(request, metadata=metadata)
```

### Приклад 3: HTTP View

```python
from contextcore import extract_token_from_http_request
from django.http import HttpResponse

def my_view(request):
    token = extract_token_from_http_request(request)
    
    if not token:
        return HttpResponse("Unauthorized", status=401)
    
    # Використовувати token...
```

---

## Висновок

✅ **Централізовані token utilities створені в contextcore!**

Тепер всі сервіси можуть використовувати однакові функції для обробки токенів, що забезпечує:
- Консистентність
- Легкість підтримки
- Можливість майбутніх покращень (JWT/Biscuit) в одному місці
