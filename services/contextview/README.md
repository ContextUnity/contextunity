# ContextView Dashboard

Django-based dashboard for monitoring and managing the ContextUnity ecosystem.

## Архітектура

### Brain + Redis як Single Source of Truth

ContextView **не має окремої БД** для execution data. Замість цього:

- **Brain (Postgres)** — single source of truth для episodic events, traces
- **Redis (Shared)** — кеш для швидких агрегацій та метаданих
- **Django DB** — тільки локальна конфігурація (Agent configs)

### Використання Redis

**Важливо**: ContextView використовує **той самий Redis instance**, що й Brain/Router для Working Memory.

#### Key Prefixes для ізоляції

```
Brain/Router keys:
  - checkpoint:dispatcher:{thread_id}     # LangGraph checkpoints
  - working_memory:{session_id}           # Hot state
  - enrichment:queue:{tenant}:{priority}  # Enrichment queue

ContextView keys:
  - contextview:cache:service_health      # Service health cache
  - contextview:cache:memory_stats        # Memory stats cache
  - contextview:cache:brain:episodes:...  # Episodic events cache
```

#### Налаштування

```bash
# .env
REDIS_URL=redis://localhost:6379/0  # Shared with Brain/Router
CELERY_BROKER_URL=${REDIS_URL}      # Celery також використовує shared Redis
```

### Data Flow

```
┌─────────────────────────────────────────────────────────┐
│              ContextView (Django)                       │
│                                                         │
│  Views:                                                 │
│  - Читають з Brain через gRPC                          │
│  - Кешують в Redis (shared) для швидкості              │
│                                                         │
│  Django Models:                                         │
│  - Тільки Agent (конфігурація)                         │
└────────────────────┬────────────────────────────────────┘
                     │
                     │ gRPC (читання)
                     ▼
┌─────────────────────────────────────────────────────────┐
│              ContextBrain                               │
│  PostgreSQL:                                            │
│  - episodic_events  ← single source of truth           │
│  - traces            ← single source of truth           │
│                                                         │
│  Redis (Working Memory):                                │
│  - LangGraph checkpoints                                │
│  - Hot state для агентів                                │
└────────────────────┬────────────────────────────────────┘
                     │
                     │ Shared Redis instance
                     ▼
┌─────────────────────────────────────────────────────────┐
│              Redis (Shared)                             │
│                                                         │
│  Brain/Router keys:                                     │
│  - checkpoint:dispatcher:*                              │
│  - working_memory:*                                     │
│  - enrichment:*                                         │
│                                                         │
│  ContextView keys:                                      │
│  - contextview:cache:*                                  │
│                                                         │
│  Celery keys:                                           │
│  - celery-task-meta-*                                   │
└─────────────────────────────────────────────────────────┘
```

## Запуск

### 1. Запустити Brain та Router

```bash
# Brain (gRPC на :50051)
cd contextbrain
python -m contextbrain.server

# Router (gRPC на :50051)
cd contextrouter
python -m contextrouter.service
```

### 2. Запустити Redis (якщо не запущений)

```bash
# Redis має бути доступний на localhost:6379
# Або встановити REDIS_URL в .env
redis-server
```

### 3. Запустити ContextView

```bash
cd contextview

# Міграції (тільки для Agent model)
python manage.py migrate

# Запуск Django
python manage.py runserver

# Celery Worker (для синхронізації кешу)
celery -A config worker -l info

# Celery Beat (планувальник)
celery -A config beat -l info
```

## Налаштування

### Environment Variables

```bash
# ContextUnity Services
CONTEXT_BRAIN_URL=localhost:50051
CONTEXT_ROUTER_URL=localhost:50051
CONTEXT_WORKER_URL=localhost:50051
CONTEXT_UNITY_URL=unity.contextunity.ts.net:50056

# Redis (Shared with Brain/Router)
REDIS_URL=redis://localhost:6379/0

# Celery (може використовувати той самий Redis)
CELERY_BROKER_URL=${REDIS_URL}
CELERY_RESULT_BACKEND=${REDIS_URL}

# Database (тільки для Agent configs)
DATABASE_URL=postgres://contextunity:contextunity@localhost:5432/contextunity
```

## Структура

```
contextview/
├── config/
│   ├── settings.py      # Django settings + Redis/Celery config
│   ├── celery.py        # Celery app configuration
│   └── urls.py          # URL routing
│
├── src/
│   ├── contextunity/
│   │   ├── models.py    # Тільки Agent model
│   │   ├── admin.py     # Django admin
│   │   ├── data/
│   │   │   ├── brain_client.py    # BrainDataClient (gRPC + Redis cache)
│   │   │   └── aggregations.py    # Aggregation utilities
│   │   ├── tasks.py     # Celery tasks для синхронізації кешу
│   │   └── api/
│   │       └── admin_client.py    # Admin API client
│   │
│   └── dashboard/
│       └── views/       # Dashboard views (використовують BrainDataClient)
│
└── README.md
```

## Як це працює

### 1. Dashboard View

```python
# src/dashboard/views/index.py

def index(request):
    # Створюємо BrainDataClient з shared Redis
    brain_client = BrainDataClient(
        brain_endpoint=settings.CONTEXT_BRAIN_URL,
        redis_url=settings.REDIS_URL,  # Shared with Brain
        key_prefix="contextview:cache:",  # Ізоляція keys
    )
    
    # Читаємо executions з Brain (з кешуванням)
    executions = await brain_client.get_agent_executions(hours=24)
    
    # Агрегуємо дані
    totals = aggregate_executions(executions)
    
    return render(request, "dashboard/index.html", {"totals": totals})
```

### 2. BrainDataClient

```python
# src/contextunity/data/brain_client.py

class BrainDataClient:
    def __init__(self, brain_endpoint, redis_url, key_prefix="contextview:cache:"):
        self.brain = BrainClient(host=brain_endpoint, mode="grpc")
        self.redis_url = redis_url  # Shared Redis
        self.key_prefix = key_prefix  # Ізоляція від Brain keys
    
    async def get_episodic_events(...):
        cache_key = f"{self.key_prefix}brain:episodes:..."
        
        # Перевірка кешу (shared Redis)
        cached = await redis.get(cache_key)
        if cached:
            return json.loads(cached)
        
        # Запит до Brain через gRPC
        events = await self.brain.query_memory(...)
        
        # Кешування в shared Redis
        await redis.setex(cache_key, 60, json.dumps(events))
        
        return events
```

### 3. Celery Tasks

```python
# src/contextunity/tasks.py

@shared_task
def sync_service_health_to_cache():
    # Отримуємо health з Admin API
    health = await admin_client.get_service_health()
    
    # Зберігаємо в shared Redis з prefix
    await redis.setex(
        "contextview:cache:service_health",
        60,
        json.dumps(health),
    )
```

## Переваги

1. ✅ **Single Source of Truth** — дані тільки в Brain
2. ✅ **Shared Redis** — один instance для всіх сервісів
3. ✅ **Key Isolation** — різні prefixes для ізоляції
4. ✅ **Швидкість** — Redis кеш для агрегацій
5. ✅ **Менше дублювання** — немає синхронізації БД

## Порівняння з попередньою архітектурою

| | Було | Стало |
|---|---|---|
| **Execution Data** | Django DB | Brain (Postgres) |
| **Cache** | Окремий Redis | Shared Redis (з Brain) |
| **Key Prefixes** | Немає | `contextview:cache:*` |
| **Синхронізація** | Celery → Django DB | Celery → Redis cache |
| **Django Models** | 7 моделей | 1 модель (Agent) |

## Testing & Implementation Reports

Implementation reports and test results are available in the [tests/](../tests/) directory:

- [Tests Index](../tests/INDEX.md) — complete index of all test reports
- [Phase 2 Report](../tests/PHASE2_FINAL_REPORT.md) — Admin Service implementation
- [Next Phases](../tests/NEXT_PHASES.md) — upcoming phases including Visualization
