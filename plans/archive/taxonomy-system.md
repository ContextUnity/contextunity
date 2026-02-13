---
title: Taxonomy System Implementation
status: in_progress
created: 2025-01-26
---

# Taxonomy System Implementation Plan

## Summary

Реалізація системи нормалізації таксономії з використанням ContextUnity архітектури:
- **ContextBrain** — джерело істини для таксономії (`catalog_taxonomy`, `gardener_pending`)
- **ContextWorker** — фонові агенти (Gardener) для AI-класифікації
- **ContextCommerce** — споживач таксономії через `BrainTaxonomyClient`
- **ContextRouter** — LLM Gateway для класифікації

## Completed ✅

### ContextWorker

- [x] Створено регістр агентів (`src/contextworker/registry.py`)
- [x] Базовий клас `BaseAgent` з lifecycle management
- [x] `GardenerAgent` — polling daemon для таксономії
- [x] `HarvesterAgent` — Temporal worker stub
- [x] `LexiconAgent` — content research stub
- [x] Конфігурація (`config.py`) з env vars
- [x] CLI entry point (`__main__.py`)
- [x] Оновлено `.env.example`
- [x] Оновлено документацію (`README.md`, `contextworker-fulldoc.md`)

### ContextCommerce

- [x] `BrainTaxonomyClient` для зв'язку з Brain
- [x] Оновлено `TaxonomyService` (normalizer.py) — використовує Brain як джерело
- [x] Додано Brain config в settings.py та .env.example
- [x] Видалено неправильну worker логіку (taxonomy_enricher, base, models)
- [x] Оновлено skill `taxonomy_manager`

## TODO 🔄

### High Priority

1. **Gardener Agent: DB Integration** ✅
   - [x] `_fetch_pending()` — query до Brain `gardener_pending`
   - [x] `_enrich_with_context()` — query до Commerce `DealerProduct`
   - [x] `_classify_via_llm()` — виклик ContextRouter
   - [x] `_save_proposals()` — update `gardener_pending`

2. **BrainTaxonomyClient: Implementation** ✅
   - [x] `_exact_match()` — SQL query keywords
   - [ ] `_vector_search()` — pgvector similarity (TODO when embeddings ready)
   - [x] `_db_create_pending()` — insert to gardener_pending

3. **TaxonomyService: Integration** ✅
   - [x] Uses BrainTaxonomyClient for lookups
   - [x] `queue_for_gardener()` method added

### Medium Priority

4. **harvester_run Integration** ✅
   - [x] Оновлено для виклику `queue_for_gardener()`

5. **Brain Admin UI**
   - [ ] UI для `gardener_pending` approval/rejection
   - [ ] Автоматичний INSERT в `catalog_taxonomy` при approval

### Low Priority

6. **Міграція даних**
   - Міграція `TaxonomyTerm`/`TaxonomyMapping` з Commerce в Brain
   - Позначити старі моделі як deprecated

7. **Observability**
   - Worker state tracking (optional table in Brain)
   - LLM cost tracking через Router response

## Environment Variables Summary

### ContextWorker
```bash
BRAIN_DATABASE_URL=postgres://...
COMMERCE_DATABASE_URL=postgres://...
CONTEXT_ROUTER_URL=http://...
CONTEXT_ROUTER_MODEL=google/gemini-2.0-flash-lite
GARDENER_POLL_INTERVAL_SEC=60
GARDENER_BATCH_SIZE=50
GARDENER_LOG_PATH=/var/log/contextworker/gardener.log
```

### ContextCommerce
```bash
CONTEXT_BRAIN_URL=localhost:50051
BRAIN_DATABASE_URL=postgres://...
BRAIN_CLIENT_MODE=grpc
```

## Files Changed

### ContextWorker
- `src/contextworker/registry.py` (new)
- `src/contextworker/config.py` (new)
- `src/contextworker/__main__.py` (new)
- `src/contextworker/agents/__init__.py` (new)
- `src/contextworker/agents/gardener.py` (new)
- `src/contextworker/agents/harvester.py` (new)
- `src/contextworker/agents/lexicon.py` (new)
- `.env.example` (updated)
- `README.md` (updated)
- `contextworker-fulldoc.md` (updated)

### ContextCommerce
- `src/harvester/services/__init__.py` (new)
- `src/harvester/services/brain_client.py` (new)
- `src/harvester/utils/normalizer.py` (refactored)
- `src/harvester/skills/taxonomy_manager/SKILL.md` (updated)
- `config/settings.py` (updated)
- `.env.example` (updated)

### Deleted
- `src/worker/taxonomy_enricher.py`
- `src/worker/base.py`
- `src/worker/models.py`
- `src/worker/admin.py`
- `src/worker/apps.py`
- `src/worker/management/`
- `src/worker/migrations/`
- `src/harvester/services/llm_matcher.py`
- `src/harvester/integrations/`
