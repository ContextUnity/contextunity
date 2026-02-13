# Аудит Репозиторіїв ContextUnity (v2)

**Дата:** 2026-01-28
**Статус:** 🟡 In Progress - Фікси Застосовані

---

## Зміст
1. [Архітектурні Проблеми](#1-архітектурні-проблеми-та-поганий-дизайн)
2. [Баги та Помилки](#2-баги-та-помилки-реалізації)
3. [Невідповідність Документації](#3-невідповідність-документації)
4. [Проблеми Безпеки](#4-проблеми-безпеки)
5. [Проблеми Навантаження](#5-проблеми-навантаження-та-масштабування)
6. [Пропущені Елементи](#6-пропущені-елементи-first-audit)
7. [Рішення та Рекомендації](#7-деталізовані-рішення)

---

## 1. Архітектурні Проблеми та Поганий Дизайн

### 🔴 CRITICAL: Розкол Harvester (ContextWorker vs ContextCommerce)

**Опис:** Логіка збору даних розділена між двома репозиторіями несумісним чином:
- `contextworker/harvester/orchestrator.py` — намагається імпортувати `from fetchers import ...` (рядки 142, 159)
- `contextcommerce/src/harvester/fetchers/` — власне модулі fetchers знаходяться тут

**Проблема:** Worker не має доступу до fetchers Commerce, оскільки вони НЕ є окремим pip-пакетом.

**Рішення:**
```
Варіант A (Швидкий): Перемістити fetchers/transformers у contextcore як shared library.
Варіант B (Повний): Перенести harvester повністю в contextworker, видаливши з commerce.
Варіант C (Temporal): Розділити відповідальність:
  - Commerce: хостить fetchers як Temporal Activities
  - Worker: викликає їх через Temporal Client
```

### 🔴 CRITICAL: Прямий Доступ до БД в Gardener

**Опис:** `contextrouter/cortex/graphs/commerce/gardener/nodes.py` містить `DBClient` клас (рядки 22-138), який використовує `psycopg` для прямого SQL.

**Проблема:** Обхід архітектури безпеки. Agенти мають комунікувати через Brain gRPC для:
- Валідації ContextToken
- Ізоляції тенантів (RLS)
- Аудиту дій

**Рішення:**
```python
# Замінити DBClient на BrainClient з contextcore
from contextcore import BrainClient

client = BrainClient(mode="grpc", host=state["brain_url"])
products = await client.get_products_for_enrichment(...)
```

### 🟡 MEDIUM: Невідповідність BrainClient API

**Опис:** `contextcore/sdk.py` експортує `BrainClient`, але він не має методу `upsert_dealer_product`, який очікується в `contextworker/harvester/orchestrator.py` (рядок 187).

**Рішення:** Розширити `BrainClient` новими методами або додати відповідні RPC в `brain.proto`.

---

## 2. Баги та Помилки Реалізації

### 🔴 Missing Ontology File

**Файл:** `contextrouter/cortex/graphs/commerce/gardener/nodes.py`, рядок 351

```python
ontology_path = Path(__file__).parent.parent.parent / "ontology" / "relations.json"
if ontology_path.exists():  # ALWAYS FALSE — file doesn't exist
    ...
else:
    ontology = {}  # KG relations will NEVER be created
```

**Рішення:** Створити файл `contextrouter/src/contextrouter/cortex/ontology/relations.json`:
```json
{
  "MADE_BY": {"source": "product", "target": "brand"},
  "USES": {"source": "product", "target": "technology"},
  "BELONGS_TO": {"source": "product", "target": "category"}
}
```

### 🟡 Hardcoded Dummy Embedding

**Файл:** `contextbrain/src/contextbrain/service.py`, рядок 36

```python
query_vec = [0.1] * 768  # Dummy embedding
```

**Проблема:** Всі запити використовують ідентичний вектор, що робить векторний пошук безглуздим.

**Рішення:** Інтегрувати реальний embedding provider (OpenAI, Vertex, або local ONNX).

### 🟡 Incorrect Fetch Pattern in PostgresKnowledgeStore

**Файл:** `contextbrain/storage/postgres/store.py`, рядок 157

```python
rows = await conn.execute(...)
return await (await rows).fetchall()  # Double await — potential bug
```

**Рішення:** Перевірити psycopg async API та виправити на правильний паттерн.

---

## 3. Невідповідність Документації

| Документ | Стверджує | Реальність |
|----------|-----------|------------|
| `plans/router/IMPLEMENTATION-ORDER.md` | Gardener в `cortex/graphs/gardener.py` | Знаходиться в `cortex/graphs/commerce/gardener/` |
| `plans/commerce/IMPLEMENTATION-ORDER.md` | Harvester migration "Core Done" | Worker не може запуститись через відсутні imports |
| `README.md` (root) | 4 core services | Реально 10+ компонентів |
| `contextworker/config.py` | Model `google/gemini-2.5-flash-lite` | Такої моделі не існує |

---

## 4. Проблеми Безпеки

### 🔴 Security Disabled by Default

**Файл:** `contextrouter/core/config/main.py`, рядок 316
```python
if security_enabled := get_bool_env("CONTEXTROUTER_SECURITY_ENABLED"):
    self.security.enabled = security_enabled
# Default: security.enabled = False
```

**Рішення:** Змінити default на `True`:
```python
self.security.enabled = get_bool_env("CONTEXTROUTER_SECURITY_ENABLED", default=True)
```

### 🔴 Django ALLOWED_HOSTS: *

**Файл:** `contextcommerce/config/settings.py`, рядок 30
```python
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["*"])
```

**Рішення:** Видалити `*` з default:
```python
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
```

### 🟡 Insecure gRPC Channel

**Файл:** `contextcore/sdk.py`, рядок 202
```python
self.channel = grpc.aio.insecure_channel(self.host)
```

**Рішення:** Додати підтримку TLS:
```python
if tls_enabled:
    credentials = grpc.ssl_channel_credentials()
    self.channel = grpc.aio.secure_channel(self.host, credentials)
```

### 🟡 Brain Service Insecure Port

**Файл:** `contextbrain/service.py`, рядок 143
```python
server.add_insecure_port("[::]:50051")
```

**Рішення:** Аналогічно додати TLS для production.

---

## 5. Проблеми Навантаження та Масштабування

### 🟡 Відсутність Rate Limiting

Жоден з сервісів не має rate limiting. При DDoS або великому навантаженні сервіси впадуть.

**Рішення:**
- Router: Додати `slowapi` middleware до FastAPI
- Brain: Додати gRPC interceptor для rate limiting
- Commerce: Додати `django-ratelimit`

### 🟡 Connection Pool Sizing

**Файл:** `contextbrain/storage/postgres/store.py`, рядки 24-25
```python
pool_min_size: int = 2,
pool_max_size: int = 10,
```

**Проблема:** Для production з високим навантаженням 10 з'єднань замало.

**Рішення:** Зробити configurable через env:
```python
pool_max_size = int(os.getenv("BRAIN_PG_POOL_MAX", "50"))
```

### 🟡 Відсутність Batch Processing Limits

`gardener/nodes.py` обробляє до 50 продуктів за раз, але немає обмеження на загальну кількість одночасних батчів.

**Рішення:** Додати семафор або черговість через Redis/Temporal.

---

## 6. Пропущені Елементи (First Audit)

При першому аудиті було пропущено:

### 6.1 Неіснуюча Модель LLM
`contextworker/config.py` використовує `google/gemini-2.5-flash-lite` — такої моделі не існує.

### 6.2 Відсутність Error Handling в BrainClient
`contextcore/sdk.py` не обробляє gRPC exceptions (Unavailable, DeadlineExceeded).

### 6.3 Дубльований Код
- `harvester/models.py` існує і в Commerce, і моделі дублюються в SQL запитах Router
- Pydantic схеми повторюються в різних сервісах

### 6.4 Відсутність Health Checks
Жоден сервіс не експонує `/health` endpoint для Kubernetes probes.

### 6.5 Missing Migrations
`contextcommerce/src/harvester/models.py` має `managed = False` для деяких таблиць, що означає, що міграції не працюватимуть автоматично.

---

## 7. Деталізовані Рішення

### Пріоритет 1: Critical (Блокери запуску)

| # | Проблема | Дія | Статус |
|---|----------|-----|--------|
| 1 | Harvester import error | HarvesterRegistry з auto-discovery | ✅ DONE |
| 2 | Missing ontology | Створено relations.json | ✅ DONE |
| 3 | Dummy embedding | LocalEmbedder з SentenceTransformers | ✅ DONE |

### Пріоритет 2: Security (Перед production)

| # | Проблема | Дія | Статус |
|---|----------|-----|--------|
| 4 | Security default off | Змінено default на True | ✅ DONE |
| 5 | ALLOWED_HOSTS * | Видалено wildcard | ✅ DONE |
| 6 | Insecure gRPC | ContextShield (premium feature) | ⏳ DEFERRED |

### Пріоритет 3: Architecture (Технічний борг)

| # | Проблема | Дія | Статус |
|---|----------|-----|--------|
| 7 | Direct DB in Gardener | Замінити на BrainClient | ⏳ TODO |
| 8 | Missing BrainClient methods | get_products, update_enrichment, upsert_dealer_product | ✅ DONE |
| 9 | Double await bug | Виправити async pattern | ⏳ TODO |
| 10 | Commerce граф детермінований | Гібридний режим (batch + agentic + manual) | ✅ DONE |

### Пріоритет 4: Operational (Масштабування)

| # | Проблема | Дія | Статус |
|---|----------|-----|--------|
| 11 | No rate limiting | Додати slowapi/interceptors | ⏳ TODO |
| 12 | Small connection pool | Зробити configurable | ⏳ TODO |
| 13 | No health checks | Додати /health endpoints | ⏳ TODO |

---

## 8. Gardener Hybrid Architecture (NEW)

Імплементовано гібридний підхід до product enrichment:

```
┌─────────────────────────────────────────────────────────────┐
│                    GARDENER FLOW                            │
├─────────────────────────────────────────────────────────────┤
│  Product → Batch (fast) → confidence < 0.7? → Agentic      │
│                                    ↓                        │
│                              human review? → Manual UI      │
└─────────────────────────────────────────────────────────────┘
```

### Три Режими:

1. **Batch Mode** (run_gardener_batch)
   - Детермінований pipeline
   - ~2-5 сек/продукт
   - Низька вартість
   - Fallback на agentic якщо confidence < 0.7

2. **Agentic Mode** (run_gardener_agentic)
   - ReAct pattern з tools
   - ~10-30 сек/продукт
   - Для складних/невизначених продуктів
   - Fallback на manual якщо agent просить

3. **Manual Mode** (queue_for_manual_review)
   - UI-based review
   - Human validates/corrects
   - Creates new KG entities

### Файли:
- `cortex/runners/commerce.py` — entry points
- `cortex/graphs/commerce/gardener/agentic_graph.py` — ReAct graph
- `cortex/graphs/commerce/gardener/ARCHITECTURE.md` — документація

---

## Висновок

Екосистема ContextUnity значно стабілізована:

1. ✅ **Harvester об'єднано** — HarvesterRegistry з auto-discovery
2. ✅ **Безпеку увімкнено** — security.enabled = True за замовчуванням
3. ✅ **Gardener гібридний** — batch + agentic + manual режими
4. ✅ **Embeddings реальні** — LocalEmbedder замість dummy
5. ✅ **Proto розділено** — brain.proto + commerce.proto
6. ⏳ **TLS/mTLS** — ContextShield (premium feature)

Залишилось:
- Замінити DBClient на BrainClient в Gardener nodes
- Виправити double await bug
- Додати rate limiting та health checks

