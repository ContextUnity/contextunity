# Plan: gRPC Integration Fixes for Commerce + Brain

> **Status:** ✅ CORE COMPLETE (Phases 1-5 done, staging tests pending)
> **Created:** 2026-01-31
> **Updated:** 2026-02-01
> **Affected:** ContextCommerce, ContextBrain, ContextCore, PinkPony

---

## 🏛️ Архітектурне рішення (ADR)

**Brain залишається незалежним gRPC сервісом.**

### Обґрунтування:

1. **Багато клієнтів** — Commerce, PinkPony, Router, та майбутні сервіси
2. **Різні технології** — Django, FastAPI, Temporal workers, CLI tools
3. **Незалежне масштабування** — Brain replicas окремо від інших сервісів
4. **Ізоляція помилок** — Bug в Commerce не валить Brain
5. **Multi-tenant** — ContextToken працює єдиним способом для всіх

### Діаграма:

```
                    ┌──────────────────────────────────────┐
                    │          ContextBrain                │
                    │     (Незалежний gRPC сервіс)         │
                    │                                      │
                    │  ├── pgvector (embeddings)           │
                    │  ├── ltree (taxonomy)                │
                    │  ├── KG edges (knowledge graph)      │
                    │  └── News storage                    │
                    └─────────────────┬────────────────────┘
                                      │ gRPC (port 50051)
            ┌─────────────┬───────────┼───────────┬─────────────┐
            │             │           │           │             │
            ▼             ▼           ▼           ▼             ▼
      ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐
      │ Commerce │  │ PinkPony │  │  Router  │  │  Worker  │  │ Future   │
      │ (Django) │  │(Temporal)│  │ (FastAPI)│  │(Temporal)│  │ Services │
      └──────────┘  └──────────┘  └──────────┘  └──────────┘  └──────────┘
```

### Альтернативи (відхилені):

| Варіант | Причина відхилення |
|---------|-------------------|
| Brain як Django App | Прив'язує до Django, не підходить для FastAPI/Temporal |
| Brain як Python library | Складніше масштабувати, shared state issues |
| Прямий SQL до Brain DB | Порушує ізоляцію, складніше multi-tenant |

---

## 📋 Executive Summary

Цей план описує виправлення інтеграції між Commerce, PinkPony та Brain через gRPC. 
Основна ціль — зберегти gRPC як production-ready сервіс, при цьому спростити розробку.

### 🏗️ Архітектура: Hybrid (Варіант C)

```
┌─────────────────────────────────────────────────────────────────────┐
│                     ContextCommerce (Django)                        │
│                                                                     │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │ Product.embedding ──► Django ORM ──► commerce PostgreSQL    │    │
│  │ (django-pgvector)     Швидкий local vector search           │    │
│  └─────────────────────────────────────────────────────────────┘    │
│                              │                                      │
│                              │ Sync via Temporal                    │
│                              ▼                                      │
│  ┌─────────────────────────────────────────────────────────────┐    │
│  │ BrainClient.search()  ──► gRPC ──► Brain PostgreSQL         │    │
│  │ BrainClient.upsert()      Taxonomy, KG, cross-tenant search │    │
│  └─────────────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────────┘
```

**Ключові рішення:**
- **django-pgvector** — для швидкого local vector search продуктів (без gRPC overhead)
- **gRPC Brain** — для taxonomy, Knowledge Graph, cross-tenant operations, news
- **Temporal** — для async sync між Django та Brain

---

## 🎯 Цілі

1. **Виправити Django signals** — делегувати async виклики в Temporal
2. **Виправити cortex/matcher.py** — правильна обробка async в sync контексті
3. **Увімкнути local mode** для development без запуску Brain сервера
4. **Об'єднати бази даних** — одна PostgreSQL з schema isolation
5. **Додати django-pgvector** — для local Product vector search (доповнює gRPC, не замінює)

---

## 🔧 Phase 1: Quick Fixes (1-2 дні)

### 1.1 Виправити catalogue/signals.py

**Проблема:** Виклик Brain закоментований, Django sync не сумісний з gRPC async.

**Рішення:** Делегувати в Temporal worker.

```python
# src/catalogue/signals.py
from django.db.models.signals import post_save
from django.dispatch import receiver
from .models import Product
import logging

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Product)
def sync_product_to_brain(sender, instance, created, **kwargs):
    """Queue product sync to Brain via Temporal."""
    if getattr(instance, "_skip_brain_sync", False):
        return

    try:
        from temporalio.client import Client
        from asgiref.sync import async_to_sync
        
        async def _schedule():
            client = await Client.connect("localhost:7233")
            await client.execute_workflow(
                "SyncProductToBrainWorkflow",
                args=[{
                    "product_id": instance.id,
                    "action": "created" if created else "updated",
                }],
                id=f"sync-product-{instance.id}",
                task_queue="commerce-tasks",
            )
        
        async_to_sync(_schedule)()
        logger.info(f"Queued product {instance.id} sync to Brain")
        
    except Exception as e:
        logger.warning(f"Failed to queue product sync: {e}")
```

**Альтернатива (простіша):** Використати Django-Q або Celery.

---

### 1.2 Виправити harvester/signals.py

Аналогічно до catalogue — делегувати в Temporal.

```python
# src/harvester/signals.py
@receiver(post_save, sender=DealerProduct)
def sync_dealer_product_to_brain(sender, instance, created, **kwargs):
    """Queue dealer product sync to Brain."""
    try:
        from asgiref.sync import async_to_sync
        from temporalio.client import Client
        
        async def _schedule():
            client = await Client.connect("localhost:7233")
            await client.start_workflow(
                "SyncDealerProductWorkflow",
                args=[{"dealer_product_id": instance.id}],
                id=f"sync-dealer-{instance.id}",
                task_queue="commerce-tasks",
            )
        
        async_to_sync(_schedule)()
        
    except Exception as e:
        logger.warning(f"Failed to queue dealer product sync: {e}")
```

---

### 1.3 Виправити cortex/matcher.py

**Проблема:** Async gRPC викликається в sync LangGraph node.

**Рішення:**

```python
# src/cortex/matcher.py
from typing import TypedDict, List, Optional
from langgraph.graph import StateGraph, END
from contextcore import ContextUnit
from asgiref.sync import async_to_sync


class MatcherState(TypedDict):
    input_unit: ContextUnit
    candidates: List[dict]
    best_match: Optional[dict]
    confidence: float


def query_brain_node(state: MatcherState):
    """Node: Query ContextBrain for semantic candidates."""
    from ..core.clients import BrainClient
    
    async def _query():
        client = BrainClient()
        unit = state["input_unit"]
        query_text = unit.payload.get("name", "")
        
        results = []
        async for resp in client.search(
            tenant_id=unit.payload.get("tenant_id", "default"),
            query_text=query_text,
            limit=10,
        ):
            results.append(resp.payload)
        return results
    
    candidates = async_to_sync(_query)()
    return {"candidates": candidates}
```

---

## 🔧 Phase 2: Local Mode (2-3 дні)

### 2.1 Перевірити BrainClient local mode

BrainClient вже підтримує `mode="local"`, але потребує перевірки:

```python
# contextcore/sdk/brain/base.py — вже існує!
if self.mode == "grpc":
    self._stub = brain_pb2_grpc.BrainServiceStub(self.channel)
else:
    from contextbrain import BrainService
    self._service = BrainService()
```

**Задача:** Переконатися, що всі методи BrainClient працюють в local mode.

### 2.2 Імплементувати local mode для всіх mixins

```python
# contextcore/sdk/brain/knowledge.py
class KnowledgeMixin:
    async def search(self, tenant_id: str, query_text: str, ...):
        if self.mode == "grpc":
            # existing gRPC code
            ...
        else:
            # Local mode — викликаємо сервіс напряму
            unit = ContextUnit(payload={...})
            # Створити mock context для gRPC
            class MockContext:
                pass
            result = await self._service.Search(unit.to_protobuf(...), MockContext())
            return ContextUnit.from_protobuf(result)
```

### 2.3 Додати development script

```bash
# contextcommerce/dev.sh
#!/bin/bash
export CONTEXT_BRAIN_MODE=local
export BRAIN_DATABASE_URL=postgresql://dev:dev@localhost:5432/brain

# Database (single instance)
docker compose up -d postgres

# Django
uv run python manage.py runserver
```

---

## 🔧 Phase 3: Schema Isolation (3-4 дні)

### 3.1 Об'єднати бази даних

**Поточний стан:**
- Commerce: `localhost:5432/commerce`
- Brain: `localhost:5433/brain`

**Новий стан:**
- Єдина БД: `localhost:5432/contextunity`
- Schemas: `commerce`, `brain`, `public`

### 3.2 Оновити Django settings

```python
# contextcommerce/src/config/settings.py
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': 'contextunity',
        'OPTIONS': {
            'options': '-c search_path=commerce,public'
        },
    },
}
```

### 3.3 Оновити Brain connection

```python
# contextbrain/src/contextbrain/storage/postgres.py
class PostgresKnowledgeStore:
    def __init__(self, dsn: str):
        # Додати schema до connection
        self.dsn = dsn
        self.schema = "brain"
        
    async def connect(self):
        self.conn = await asyncpg.connect(self.dsn)
        await self.conn.execute(f"SET search_path TO {self.schema}")
```

### 3.4 Міграція даних

```sql
-- Create unified database
CREATE DATABASE contextunity;

-- Create schemas
\c contextunity
CREATE SCHEMA commerce;
CREATE SCHEMA brain;

-- Grant permissions
GRANT ALL ON SCHEMA commerce TO commerce_user;
GRANT ALL ON SCHEMA brain TO brain_user;

-- Enable extensions in public (shared)
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS ltree;
```

---

## 🔧 Phase 4: django-pgvector Integration (2-3 дні)

> **ВАЖЛИВО:** django-pgvector НЕ замінює gRPC Brain.  
> Це доповнення для швидкого local search продуктів в Commerce.

### 4.0 Коли що використовувати (Hybrid Architecture)

| Операція | Спосіб | Чому |
|----------|--------|------|
| **Product search** (Commerce) | django-pgvector | Швидко, без network overhead |
| **Product sync to Brain** | gRPC + Temporal | Brain = source of truth для KG |
| **Taxonomy lookup** | gRPC Brain | Taxonomy живе тільки в Brain |
| **News search** (PinkPony) | gRPC Brain | News живе тільки в Brain |
| **Cross-tenant search** | gRPC Brain | Ізоляція через ContextToken |
| **Knowledge Graph traversal** | gRPC Brain | KG edges тільки в Brain |

### 4.1 Додати залежність

```toml
# contextcommerce/pyproject.toml
[project.dependencies]
pgvector = ">=0.3.0"
```

### 4.2 Додати vector field до Product

```python
# src/catalogue/models.py
from pgvector.django import VectorField

class Product(AbstractProduct):
    # Existing fields...
    
    # Vector embedding for LOCAL semantic search
    # (Also synced to Brain for KG operations via Temporal)
    embedding = VectorField(dimensions=1536, null=True)
    embedding_model = models.CharField(max_length=50, default="text-embedding-3-small")
    embedding_updated_at = models.DateTimeField(null=True)
    
    # Reference to Brain record (for KG operations)
    brain_unit_id = models.CharField(max_length=36, null=True, db_index=True)
```

### 4.3 Додати ProductSearchMixin

```python
# src/catalogue/search.py
from pgvector.django import CosineDistance

class ProductSearchMixin:
    @classmethod
    def semantic_search(cls, query_embedding: list[float], limit: int = 10):
        """Local vector search - fast, no gRPC overhead."""
        return cls.objects.filter(
            embedding__isnull=False
        ).annotate(
            distance=CosineDistance('embedding', query_embedding)
        ).order_by('distance')[:limit]
    
    @classmethod
    def hybrid_search(cls, query: str, query_embedding: list[float], limit: int = 10):
        """Combine full-text and semantic search - local only."""
        from django.contrib.postgres.search import SearchVector, SearchRank
        from django.db.models import F
        
        return cls.objects.filter(
            embedding__isnull=False
        ).annotate(
            text_rank=SearchRank(SearchVector('title', 'description'), query),
            vector_distance=CosineDistance('embedding', query_embedding),
            # Hybrid score: 0.7 * semantic + 0.3 * text
            hybrid_score=(0.7 * (1 - F('vector_distance'))) + (0.3 * F('text_rank'))
        ).order_by('-hybrid_score')[:limit]
```

### 4.4 Hybrid Matcher: Local + Brain

```python
# src/cortex/matcher.py
def query_brain_node(state: MatcherState):
    """
    Hybrid search strategy:
    1. FAST: Local django-pgvector for product candidates
    2. RICH: gRPC Brain for taxonomy & KG enrichment
    """
    from catalogue.models import Product
    from asgiref.sync import async_to_sync
    
    # Step 1: Fast local vector search
    query_embedding = state.get("query_embedding")
    if query_embedding:
        local_candidates = list(Product.semantic_search(
            query_embedding=query_embedding,
            limit=20,
        ))
    else:
        local_candidates = []
    
    # Step 2: Enrich with Brain taxonomy (if needed)
    if state.get("enrich_taxonomy", False):
        from ..core.clients import BrainClient
        
        async def _enrich():
            client = BrainClient()
            enriched = []
            for product in local_candidates:
                # Get taxonomy path from Brain
                taxonomy = await client.get_taxonomy(
                    tenant_id=state.get("tenant_id", "default"),
                    domain="categories",
                )
                product.taxonomy_path = _match_taxonomy(product, taxonomy)
                enriched.append(product)
            return enriched
        
        local_candidates = async_to_sync(_enrich)()
    
    return {"candidates": [p.to_dict() for p in local_candidates]}
```

### 4.5 Sync embeddings to Brain (for KG)

При збереженні embedding в Commerce, також синхронізуємо в Brain:

```python
# src/catalogue/signals.py
@receiver(post_save, sender=Product)
def sync_embedding_to_brain(sender, instance, **kwargs):
    """Sync product embedding to Brain for KG operations."""
    if not instance.embedding:
        return
    
    if getattr(instance, "_skip_brain_sync", False):
        return
    
    # Queue async sync via Temporal
    from temporalio.client import Client
    from asgiref.sync import async_to_sync
    
    async def _schedule():
        client = await Client.connect("localhost:7233")
        await client.start_workflow(
            "SyncProductEmbeddingToBrain",
            args=[{
                "product_id": instance.id,
                "brain_unit_id": instance.brain_unit_id,
            }],
            id=f"sync-embedding-{instance.id}",
            task_queue="commerce-tasks",
        )
    
    try:
        async_to_sync(_schedule)()
    except Exception as e:
        logger.warning(f"Failed to queue embedding sync: {e}")
```

---

## 🔧 Phase 5: Temporal Workflows (2-3 дні)

### 5.1 Створити SyncProductToBrainWorkflow

```python
# contextworker/src/contextworker/workflows/commerce_sync.py
from temporalio import workflow
from temporalio.common import RetryPolicy
from datetime import timedelta


@workflow.defn
class SyncProductToBrainWorkflow:
    @workflow.run
    async def run(self, params: dict) -> dict:
        product_id = params["product_id"]
        
        # 1. Fetch product from Commerce
        product = await workflow.execute_activity(
            "fetch_product",
            args=[product_id],
            start_to_close_timeout=timedelta(seconds=30),
        )
        
        # 2. Generate embedding
        embedding = await workflow.execute_activity(
            "generate_embedding",
            args=[product["content"]],
            start_to_close_timeout=timedelta(seconds=60),
            retry_policy=RetryPolicy(maximum_attempts=3),
        )
        
        # 3. Upsert to Brain
        result = await workflow.execute_activity(
            "upsert_to_brain",
            args=[{
                "tenant_id": product["tenant_id"],
                "content": product["content"],
                "embedding": embedding,
                "metadata": product["metadata"],
            }],
            start_to_close_timeout=timedelta(seconds=30),
        )
        
        return {"status": "synced", "brain_id": result["id"]}
```

### 5.2 Зареєструвати activities

```python
# contextworker/src/contextworker/activities/commerce.py
from temporalio import activity
from contextcore.sdk import BrainClient


@activity.defn
async def fetch_product(product_id: int) -> dict:
    """Fetch product from Commerce database."""
    import httpx
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"http://commerce:8000/api/products/{product_id}/")
        return resp.json()


@activity.defn
async def upsert_to_brain(data: dict) -> dict:
    """Upsert product to Brain."""
    client = BrainClient()
    result = await client.upsert(
        tenant_id=data["tenant_id"],
        content=data["content"],
        source_type="product",
        metadata=data["metadata"],
    )
    return {"id": result.unit_id}
```

---

## 📊 Checklist

### Phase 1: Quick Fixes ✅ DONE
- [x] Виправити `catalogue/signals.py` — Temporal delegation
- [x] Виправити `harvester/signals.py` — Temporal delegation
- [x] Виправити `cortex/matcher.py` — async_to_sync + hybrid search
- [x] Додати тести для signals (test_signals.py)

### Phase 2: Local Mode ✅ DONE
- [x] Перевірити `BrainClient(mode="local")`
- [x] Імплементувати local mode для всіх mixins (Knowledge, Commerce)
- [x] Створити `dev.sh` script
- [x] Оновити документацію (MULTI_SERVICE_GUIDE.md)

### Phase 3: Schema Isolation ✅ DONE
- [x] Створити migration script для об'єднання баз
- [ ] Оновити Django settings (manual - project-specific)
- [x] Оновити Brain connection (schema support in base.py)
- [ ] Тестування на staging

### Phase 4: django-pgvector ✅ DONE
- [x] Додати pgvector залежність
- [x] Додати `embedding` field до Product (готове, потрібна міграція)
- [x] Створити ProductSearchMixin
- [x] Інтегрувати в matcher

### Phase 5: Temporal Workflows ✅ DONE
- [x] Створити SyncProductToBrainWorkflow
- [x] Створити SyncDealerProductToBrainWorkflow
- [x] Створити activities (fetch_product, fetch_dealer_product, upsert_to_brain)
- [x] Зареєструвати в Worker (temporal/worker.py)
- [ ] End-to-end тест

---

## 📅 Timeline

| Phase | Duration | Dependencies |
|-------|----------|--------------|
| Phase 1 | 1-2 дні | — |
| Phase 2 | 2-3 дні | Phase 1 |
| Phase 3 | 3-4 дні | Phase 2 |
| Phase 4 | 2-3 дні | Phase 3 |
| Phase 5 | 2-3 дні | Phase 1, 4 |

**Total: 10-15 днів**

---

## 🚨 Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Django ORM blocking | High | Use Temporal for all Brain calls |
| Schema migration data loss | Critical | Backup + staging test first |
| Local mode incompatibility | Medium | Feature flag + fallback to gRPC |
| Temporal workflow failures | Medium | Retry policies + dead letter queue |

---

## 📚 References

- [BrainClient SDK](/home/oleksii/Projects/cu/contextcore/src/contextcore/sdk/brain/)
- [Commerce Signals](/home/oleksii/Projects/cu/contextcommerce/src/catalogue/signals.py)
- [Temporal Workflows](https://docs.temporal.io/workflows)
- [django-pgvector](https://github.com/pgvector/pgvector-python#django)
