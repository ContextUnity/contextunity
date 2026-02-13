# Аналіз пріоритетів реалізації — ContextUnity Improvements

Оцінка доцільності, швидкості та якісного впливу кожного покращення з чеклісту.

## Методологія оцінки

- **Доцільність** (1-5): Наскільки це потрібно зараз? Чи вирішує реальну проблему?
- **Швидкість** (1-5): Складність реалізації (1 = швидко, 5 = дуже складно)
- **Вплив** (1-5): Як сильно це покращить систему? (1 = мінімальний, 5 = критичний)

**Приоритет = (Доцільність × Вплив) / Швидкість**

---

## 1. Sub-Agent Spawning (Розширення ContextRouter)

### 1.1 Tool `spawn_subagent` для Dispatcher

**Поточний стан:**
- ✅ `SubAgentSpawner` вже реалізовано (`contextrouter/cortex/subagents/spawner.py`)
- ✅ `SubAgentOrchestrator` вже реалізовано
- ⚠️ НЕ зареєстровано як tool для Dispatcher
- ⚠️ НЕ інтегровано в Dispatcher Graph

**Що потрібно:**
```python
# contextrouter/modules/tools/subagent_tools.py

@tool
async def spawn_subagent(
    task: dict,
    agent_type: str = "task_executor",
    strategy: str = "sequential",
) -> dict:
    """Spawn a sub-agent to handle a specific task.
    
    Use this when:
    - Task requires specialized processing
    - Task can be parallelized
    - Task needs isolation from main agent
    """
    spawner = SubAgentSpawner()
    subagent_id = await spawner.spawn_subagent(
        parent_agent_id="dispatcher",
        task=task,
        agent_type=agent_type,
        # ... isolation context from state
    )
    return {"subagent_id": subagent_id, "status": "spawned"}
```

**Оцінка:**
- **Доцільність**: ⭐⭐⭐⭐⭐ (5/5) — критично для масштабування
- **Швидкість**: ⭐⭐ (2/5) — ~2-4 години (вже є spawner, треба тільки tool wrapper)
- **Вплив**: ⭐⭐⭐⭐⭐ (5/5) — дозволяє паралельну обробку, ізоляцію, масштабування

**Приоритет**: (5 × 5) / 2 = **12.5** — **ВИСОКИЙ**

---

### 1.2 System Prompt Generation для субагентів

**Поточний стан:**
- ✅ Є приклади генерації prompt (news_engine, commerce)
- ⚠️ Немає універсального механізму для субагентів
- ⚠️ Немає інтеграції з Brain Semantic Memory

**Що потрібно:**
```python
# contextrouter/cortex/subagents/prompt_generator.py

class SubAgentPromptGenerator:
    """Generate system prompts for sub-agents using Brain Semantic Memory."""
    
    async def generate_manifest(
        self,
        task: dict,
        agent_type: str,
        tenant_id: str,
    ) -> str:
        """Generate sub-agent manifest from Brain knowledge."""
        # 1. Query Brain Semantic Memory for relevant knowledge
        # 2. Query Procedural Memory for tool examples
        # 3. Build system prompt with context
        pass
```

**Оцінка:**
- **Доцільність**: ⭐⭐⭐⭐ (4/5) — покращує якість субагентів
- **Швидкість**: ⭐⭐⭐ (3/5) — ~4-6 годин (потрібна інтеграція з Brain)
- **Вплив**: ⭐⭐⭐⭐ (4/5) — субагенти будуть більш контекстно-обізнані

**Приоритет**: (4 × 4) / 3 = **5.3** — **СЕРЕДНІЙ**

---

### 1.3 Tracing Integration

**Поточний стан:**
- ✅ `trace_id` вже передається через `IsolationContext`
- ✅ `ContextUnit` має `trace_id` field
- ✅ Brain Integration записує steps з `trace_id`
- ⚠️ Немає автоматичного propagation в Dispatcher Graph

**Що потрібно:**
```python
# В DispatcherState додати trace_id
# В spawn_subagent автоматично передавати trace_id з state
```

**Оцінка:**
- **Доцільність**: ⭐⭐⭐⭐⭐ (5/5) — критично для debugging
- **Швидкість**: ⭐ (1/5) — ~30 хвилин (вже є, треба тільки propagation)
- **Вплив**: ⭐⭐⭐⭐ (4/5) — покращує observability

**Приоритет**: (5 × 4) / 1 = **20** — **ДУЖЕ ВИСОКИЙ** (Quick Win!)

---

## 2. Execution Environments (Розширення ContextWorker)

### 2.1 Finalize Executors (Docker, k3s, Pulumi)

**Поточний стан:**
- ⚠️ Тільки плани в `worker-execution-environments.md`
- ❌ Немає реалізації `DockerExecutor`, `K3sExecutor`, `PulumiExecutor`
- ✅ `TemporalExecutor` вже є

**Що потрібно:**
```python
# contextworker/environments/docker.py
# contextworker/environments/k3s.py
# contextworker/environments/pulumi.py
```

**Оцінка:**
- **Доцільність**: ⭐⭐⭐ (3/5) — корисно, але не критично зараз
- **Швидкість**: ⭐⭐⭐⭐ (4/5) — ~8-12 годин (потрібна інтеграція з Docker/k3s/Pulumi)
- **Вплив**: ⭐⭐⭐ (3/5) — розширює можливості, але Temporal покриває більшість випадків

**Приоритет**: (3 × 3) / 4 = **2.25** — **НИЗЬКИЙ** (можна відкласти)

**Рекомендація**: Спочатку використовувати Temporal для всіх workflows. Docker/k3s/Pulumi додати пізніше, коли з'явиться реальна потреба.

---

### 2.2 ContextToken Security в Worker

**Поточний стан:**
- ✅ `ContextToken` вже є в `contextcore`
- ✅ Перевірки є в Router/Brain (`@require_permission`, `check_security_scopes`)
- ❌ Немає перевірок в Worker перед виконанням коду

**Що потрібно:**
```python
# contextworker/subagents/executor.py

async def execute_subagent(...):
    # Перевірка ContextToken перед виконанням
    if not token.has_permission("worker:execute"):
        raise PermissionError("Missing worker:execute permission")
    
    # Перевірка SecurityScopes
    if not token.can_write(unit.security):
        raise PermissionError("Insufficient write permissions")
```

**Оцінка:**
- **Доцільність**: ⭐⭐⭐⭐⭐ (5/5) — критично для безпеки
- **Швидкість**: ⭐⭐ (2/5) — ~2-3 години (вже є інфраструктура)
- **Вплив**: ⭐⭐⭐⭐⭐ (5/5) — запобігає несанкціонованому виконанню коду

**Приоритет**: (5 × 5) / 2 = **12.5** — **ВИСОКИЙ**

---

## 3. Auto-Deploy System (Infrastructure-as-Agent)

### 3.1 Deploy Tool через PulumiExecutor

**Поточний стан:**
- ⚠️ План є, але `PulumiExecutor` не реалізовано
- ❌ Немає `deploy_via_pulumi` tool
- ❌ Немає `Architect Agent`

**Що потрібно:**
1. Реалізувати `PulumiExecutor`
2. Зареєструвати `deploy_via_pulumi` tool
3. Створити `Architect Agent` profile

**Оцінка:**
- **Доцільність**: ⭐⭐ (2/5) — корисно, але не критично (є Pulumi CLI)
- **Швидкість**: ⭐⭐⭐⭐⭐ (5/5) — ~16-24 години (складна інтеграція)
- **Вплив**: ⭐⭐⭐ (3/5) — автоматизує деплой, але не критично

**Приоритет**: (2 × 3) / 5 = **1.2** — **ДУЖЕ НИЗЬКИЙ**

**Рекомендація**: Відкласти до моменту, коли з'явиться реальна потреба в автоматичному деплої через агентів.

---

### 3.2 Git Integration для Auto-Deploy

**Оцінка:**
- **Доцільність**: ⭐ (1/5) — можна використовувати GitHub Actions
- **Швидкість**: ⭐⭐⭐⭐ (4/5) — ~8-12 годин
- **Вплив**: ⭐⭐ (2/5) — зручно, але не критично

**Приоритет**: (1 × 2) / 4 = **0.5** — **ДУЖЕ НИЗЬКИЙ**

---

## 4. Admin Dashboard & Observability

### 4.1 Admin gRPC Service Methods

**Поточний стан:**
- ✅ `AdminClient` вже є з методами `ListAgents`, `GetTraceDetails`
- ⚠️ Але серверна реалізація (`AdminService`) не реалізована
- ✅ MCP server вже є з цими методами

**Що потрібно:**
```python
# contextunity/service/admin_service.py (або в ContextView)

class AdminService(admin_pb2_grpc.AdminServiceServicer):
    async def ListAgents(self, request, context):
        # Читати з Brain episodic memory + ContextView Agent configs
        pass
    
    async def GetTraceDetails(self, request, context):
        # Читати з Brain через trace_id
        pass
```

**Оцінка:**
- **Доцільність**: ⭐⭐⭐⭐ (4/5) — потрібно для моніторингу
- **Швидкість**: ⭐⭐⭐ (3/5) — ~4-6 годин (потрібна інтеграція з Brain)
- **Вплив**: ⭐⭐⭐⭐ (4/5) — покращує observability

**Приоритет**: (4 × 4) / 3 = **5.3** — **СЕРЕДНІЙ**

---

### 4.2 MCP Integration

**Поточний стан:**
- ✅ MCP server вже реалізовано (`contextview/src/contextunity/mcp/server.py`)
- ✅ Всі необхідні tools вже є
- ✅ AdminClient вже інтегровано

**Оцінка:**
- **Доцільність**: ⭐⭐⭐ (3/5) — зручно для Cursor, але не критично
- **Швидкість**: ⭐ (1/5) — вже реалізовано!
- **Вплив**: ⭐⭐⭐ (3/5) — покращує developer experience

**Приоритет**: (3 × 3) / 1 = **9** — **ВИСОКИЙ** (вже готово!)

---

### 4.3 Visualization (Agent Hierarchy)

**Поточний стан:**
- ✅ `provenance` field вже є в `ContextUnit`
- ⚠️ Немає візуалізації parent-child агентів
- ⚠️ Dashboard views не показують ієрархію

**Що потрібно:**
```python
# contextview/src/dashboard/views/agents.py

def agent_hierarchy(request, agent_id):
    # Читати з Brain episodic memory
    # Побудувати дерево parent-child через provenance
    # Візуалізувати через D3.js або ECharts
```

**Оцінка:**
- **Доцільність**: ⭐⭐⭐ (3/5) — корисно для debugging
- **Швидкість**: ⭐⭐⭐ (3/5) — ~4-6 годин
- **Вплив**: ⭐⭐⭐ (3/5) — покращує розуміння системи

**Приоритет**: (3 × 3) / 3 = **3** — **НИЗЬКИЙ**

---

## 5. Memory & Context (ContextBrain)

### 5.1 Context Isolation

**Поточний стан:**
- ✅ `session_id`, `tenant_id` вже використовуються
- ✅ `IsolationContext` вже реалізовано
- ✅ Brain Integration записує з правильними контекстами

**Оцінка:**
- **Доцільність**: ⭐⭐⭐⭐⭐ (5/5) — критично для multi-tenancy
- **Швидкість**: ⭐ (1/5) — вже реалізовано!
- **Вплив**: ⭐⭐⭐⭐⭐ (5/5) — забезпечує безпеку та ізоляцію

**Приоритет**: (5 × 5) / 1 = **25** — **ДУЖЕ ВИСОКИЙ** (вже готово!)

---

### 5.2 Tool Discovery через Brain

**Поточний стан:**
- ✅ `ToolRegistry` вже є в Router
- ✅ `discover_all_tools()` вже працює
- ⚠️ Немає індексації нових tools в Brain Procedural Memory

**Що потрібно:**
```python
# При реєстрації нового tool
# Автоматично індексувати в Brain Procedural Memory
# Для подальшого semantic search
```

**Оцінка:**
- **Доцільність**: ⭐⭐⭐ (3/5) — корисно для dynamic discovery
- **Швидкість**: ⭐⭐⭐ (3/5) — ~4-6 годин
- **Вплив**: ⭐⭐⭐ (3/5) — покращує пошук tools

**Приоритет**: (3 × 3) / 3 = **3** — **НИЗЬКИЙ**

---

## Підсумкова таблиця пріоритетів

| Покращення | Доцільність | Швидкість | Вплив | Приоритет | Статус |
|------------|-------------|-----------|-------|-----------|--------|
| **1.3 Tracing Integration** | 5 | 1 | 4 | **20.0** | ⚠️ Потрібно propagation |
| **5.1 Context Isolation** | 5 | 1 | 5 | **25.0** | ✅ Вже готово |
| **1.1 Tool `spawn_subagent`** | 5 | 2 | 5 | **12.5** | ⚠️ Потрібен tool wrapper |
| **2.2 ContextToken Security** | 5 | 2 | 5 | **12.5** | ❌ Потрібна реалізація |
| **4.2 MCP Integration** | 3 | 1 | 3 | **9.0** | ✅ Вже готово |
| **1.2 System Prompt Generation** | 4 | 3 | 4 | **5.3** | ❌ Потрібна реалізація |
| **4.1 Admin gRPC Service** | 4 | 3 | 4 | **5.3** | ⚠️ Потрібна серверна реалізація |
| **4.3 Visualization** | 3 | 3 | 3 | **3.0** | ❌ Потрібна реалізація |
| **5.2 Tool Discovery** | 3 | 3 | 3 | **3.0** | ❌ Потрібна реалізація |
| **2.1 Executors (Docker/k3s/Pulumi)** | 3 | 4 | 3 | **2.25** | ❌ Потрібна реалізація |
| **3.1 Auto-Deploy System** | 2 | 5 | 3 | **1.2** | ❌ Потрібна реалізація |
| **3.2 Git Integration** | 1 | 4 | 2 | **0.5** | ❌ Потрібна реалізація |

---

## Рекомендації по пріоритетам

### 🔥 Критичні (зробити зараз)

1. **Tracing Integration** (Приоритет: 20.0)
   - ⏱️ Час: ~30 хвилин
   - 💰 Вартість: Мінімальна
   - 🎯 Вплив: Покращує debugging та observability
   - **Дія**: Додати `trace_id` propagation в Dispatcher Graph

2. **ContextToken Security в Worker** (Приоритет: 12.5)
   - ⏱️ Час: ~2-3 години
   - 💰 Вартість: Низька
   - 🎯 Вплив: Критично для безпеки
   - **Дія**: Додати перевірки в `SubAgentExecutor`

3. **Tool `spawn_subagent`** (Приоритет: 12.5)
   - ⏱️ Час: ~2-4 години
   - 💰 Вартість: Низька
   - 🎯 Вплив: Дозволяє масштабування
   - **Дія**: Зареєструвати tool, інтегрувати в Dispatcher

### 📊 Важливі (зробити скоро)

4. **System Prompt Generation** (Приоритет: 5.3)
   - ⏱️ Час: ~4-6 годин
   - 💰 Вартість: Середня
   - 🎯 Вплив: Покращує якість субагентів

5. **Admin gRPC Service** (Приоритет: 5.3)
   - ⏱️ Час: ~4-6 годин
   - 💰 Вартість: Середня
   - 🎯 Вплив: Покращує моніторинг

### 🔮 Можна відкласти

6. **Visualization** (Приоритет: 3.0)
7. **Tool Discovery** (Приоритет: 3.0)
8. **Executors (Docker/k3s/Pulumi)** (Приоритет: 2.25)
9. **Auto-Deploy System** (Приоритет: 1.2)
10. **Git Integration** (Приоритет: 0.5)

---

## Висновки

### ✅ Вже готово (не потрібно робити)

- Context Isolation — повністю реалізовано
- MCP Integration — повністю реалізовано
- SubAgentSpawner/Orchestrator — базова реалізація готова

### 🚀 Quick Wins (високий приоритет, низька складність)

1. **Tracing Integration** — ~30 хвилин, приоритет 20.0
2. **ContextToken Security** — ~2-3 години, приоритет 12.5
3. **Tool `spawn_subagent`** — ~2-4 години, приоритет 12.5

**Загальний час для Quick Wins: ~5-8 годин**

### 📈 Середньострокові покращення

- System Prompt Generation — ~4-6 годин
- Admin gRPC Service — ~4-6 годин

**Загальний час: ~8-12 годин**

### ⏸️ Відкласти

- Executors (Docker/k3s/Pulumi) — поки використовувати Temporal
- Auto-Deploy System — поки використовувати Pulumi CLI
- Git Integration — поки використовувати GitHub Actions

---

## Рекомендований порядок реалізації

### Фаза 1: Quick Wins (1 день)
1. Tracing Integration
2. ContextToken Security в Worker
3. Tool `spawn_subagent`

### Фаза 2: Важливі покращення (1-2 дні)
4. System Prompt Generation
5. Admin gRPC Service

### Фаза 3: Nice-to-have (за потреби)
6. Visualization
7. Tool Discovery через Brain

### Фаза 4: Відкласти (коли з'явиться потреба)
8. Executors (Docker/k3s/Pulumi)
9. Auto-Deploy System
10. Git Integration
