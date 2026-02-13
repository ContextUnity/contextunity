# Наступні Фази та Дії

**Останнє оновлення:** 2026-02-01

---

## ✅ Завершені Фази

### Phase 1: Quick Wins ✅ COMPLETED
- ✅ Tracing Integration
- ✅ ContextToken Security
- ✅ Tool `spawn_subagent`

### Phase 2: Important Improvements ✅ COMPLETED
- ✅ System Prompt Generation
- ✅ Admin gRPC Service

### Token & Trace Propagation ✅ COMPLETED
- ✅ Token Serialization (повний token з permissions)
- ✅ BrainClient Token Forwarding
- ✅ Router Token Forwarding
- ✅ Trace ID Propagation
- ✅ Provenance Tracking

### Brain gRPC Integration ✅ COMPLETED
- ✅ Розширено brain.proto
- ✅ Реалізовано handlers
- ✅ Міграція Gardener на BrainClient

---

## ✅ Завершені Tasks (2026-02-01)

### 1. WorkerClient Token Forwarding ✅ COMPLETED

**Статус:** ✅ Completed  
**Пріоритет:** 🔴 High  
**Час:** ~2-4 години

**Що виконано:**
- ✅ Оновлено `WorkerClient` для передачі token через gRPC metadata
- ✅ Додано token validation в Worker handlers
- ✅ Оновлено `SubAgentExecutor` для передачі token

**Звіт:** `tests/PHASE3_IMPLEMENTATION_REPORT.md`

---

### 2. Trace Recording в Brain Episodic Memory ✅ COMPLETED

**Статус:** ✅ Completed  
**Пріоритет:** 🟡 Medium  
**Час:** ~2-4 години

**Що виконано:**
- ✅ Перевірено що всі трейси записуються в Brain Episodic Memory
- ✅ Додано збереження trace_id в metadata
- ✅ Перевірено що trace_id правильно зберігається

**Звіт:** `tests/TRACE_RECORDING_REPORT.md`

---

### 3. End-to-End Tests ✅ COMPLETED

**Статус:** ✅ Completed  
**Пріоритет:** 🟡 Medium  
**Час:** ~4-6 годин

**Що виконано:**
- ✅ Додано тести для token/trace propagation
- ✅ Додано тести для end-to-end flow Router → Brain → Worker
- ✅ Додано тести для provenance tracking

**Файли:**
- `tests/phase3_test_token_trace_propagation.py`
- `tests/phase3_test_end_to_end.py`

---

### 4. Phase 3.1 Visualization (Agent Hierarchy) ✅ COMPLETED

**Статус:** ✅ Completed  
**Пріоритет:** 🟢 Medium  
**Час:** ~4-6 годин

**Що виконано:**
- ✅ Візуалізація ієрархії агентів через provenance
- ✅ Parent-child agent relationships
- ✅ Visual tree/graph representation (ECharts)
- ✅ Інтеграція з ContextView dashboard

**Файли:**
- `contextview/src/dashboard/views/agents.py` - додано hierarchy view
- `contextview/src/templates/dashboard/agent_hierarchy.html` - створено template

---

### 5. Phase 3.2 Tool Discovery через Brain ✅ COMPLETED

**Статус:** ✅ Completed  
**Пріоритет:** 🟢 Medium  
**Час:** ~4-6 годин

**Що виконано:**
- ✅ Автоматичне індексування нових tools в Brain Procedural Memory
- ✅ Semantic search для tools на основі task description
- ✅ Dynamic tool discovery для sub-agents

**Файли:**
- `contextrouter/modules/tools/__init__.py` - додано Brain indexing

---

## 🎯 Alternative: Critical Features

### Option A: Matcher Agent 🎯

**Статус:** 📋 Pending  
**Пріоритет:** 🟡 High  
**Час:** ~1-2 дні

**Що потрібно:**
- Створити Matcher Graph в Router
- Vector search для пошуку схожих товарів
- Rule matching для точного зіставлення
- Інтеграція з Commerce для збереження результатів

**Файли:**
- `contextrouter/src/contextrouter/cortex/graphs/commerce/matcher/graph.py` (створити)
- `contextrouter/src/contextrouter/cortex/graphs/commerce/matcher/tools.py` (створити)
- Інтеграція з Commerce gRPC

**План:** `plans/commerce/canonical-product-model.md`

---

### Option B: Lexicon Agent 📝

**Статус:** 📋 Pending  
**Пріоритет:** 🟢 Medium  
**Час:** ~1-2 дні

**Що потрібно:**
- AI research для Wiki content (Perplexity)
- Content generation для брендів/технологій
- Інтеграція з Commerce Wiki

**План:** `plans/commerce/ai-agents-pipeline.md`

---

## 📊 Наступні Кроки

### ⏳ Тестування та Валідація (Рекомендовано)

**Пріоритет:** 🟡 Medium  
**Час:** ~2-4 години

**Що потрібно:**
- Запустити тести для перевірки end-to-end flow
- Перевірити візуалізацію в браузері
- Перевірити індексування tools в Brain
- Валідувати token/trace propagation в реальному середовищі

**Коли робити:** Зараз, перед переходом до нових фаз

---

### 🎯 Matcher Agent (Якщо потрібна функціональність)

**Пріоритет:** 🟡 High  
**Час:** ~1-2 дні

**Чому:**
- ✅ Ключова функціональність для Commerce
- ✅ Автоматизує важливий процес (50k → 9k products)
- ✅ Покращує продуктивність

**Що потрібно:**
- Створити Matcher Graph в Router
- Vector search для пошуку схожих товарів
- Rule matching для точного зіставлення
- Інтеграція з Commerce для збереження результатів

**План:** `plans/commerce/ai-agents-pipeline.md`

---

### 📝 Lexicon Agent (Якщо потрібен контент)

**Пріоритет:** 🟢 Medium  
**Час:** ~1-2 дні

**Що потрібно:**
- AI research для Wiki content (Perplexity)
- Content generation для брендів/технологій
- Інтеграція з Commerce Wiki

**План:** `plans/commerce/ai-agents-pipeline.md`

---

## 🗓️ Implementation Order

### Рекомендований Порядок:

1. **WorkerClient Token Forwarding** (2-4 год) - 🔴 High
2. **Trace Recording в Brain** (2-4 год) - 🟡 Medium
3. **End-to-End Tests** (4-6 год) - 🟡 Medium
4. **Phase 3.1 Visualization** (4-6 год) - 🟢 Medium
5. **Phase 3.2 Tool Discovery** (4-6 год) - 🟢 Medium

**Альтернативно:**
- **Matcher Agent** (1-2 дні) - якщо потрібна функціональність
- **Lexicon Agent** (1-2 дні) - якщо потрібен контент

---

## 📚 Посилання

- [Tests Index](./INDEX.md)
- [Critical Priorities](./CRITICAL_PRIORITIES.md)
- [Phase 3 Plan](./PHASE3_PLAN.md)
- [Token Trace Propagation Report](./TOKEN_TRACE_PROPAGATION_REPORT.md)
- [Implementation Priority Analysis](../plans/net/implementation-priority-analysis.md)
