# Self-Healing Integration в Dispatcher Graph

Детальний план інтеграції self-healing subgraph в Dispatcher Graph з механізмом сповіщень та автоматичного виправлення.

## Як Dispatcher Graph бачить Self-Healing Subgraph

### Інтеграція через Tools

**Self-Healing tools автоматично доступні в Dispatcher Graph:**

```python
# contextrouter/src/contextrouter/cortex/graphs/self_healing/tools.py

# Всі tools реєструються через register_tool()
register_tool(check_agent_status)
register_tool(analyze_error)
register_tool(restart_service)
register_tool(scale_service)
register_tool(get_service_logs)
register_tool(fix_code_error)
register_tool(evaluate_healing_result)
register_tool(orchestrate_agents)
```

**Dispatcher автоматично знаходить ці tools через `discover_all_tools()`:**

```python
# contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/builder.py

async def agent_node(state: DispatcherState) -> dict[str, Any]:
    # Discover all available tools (включає self-healing tools)
    tools = discover_all_tools()
    
    # LLM може використовувати будь-який tool, включаючи self-healing
    llm_with_tools = llm.bind_tools(tools)
```

### Інтеграція через Subgraph

**Self-Healing subgraph може бути викликаний з Dispatcher:**

```python
# В agent_node перевіряється error_detected flag
if error_detected and not healing_triggered:
    healing_graph = build_self_healing_graph()
    healing_result = await healing_graph.ainvoke({})
```

## Що викликає реакцію (сповіщення)

### Механізм сповіщень

**1. Health Check Notifications:**

```python
# contextunity/src/contextunity/monitoring/notification_handler.py

async def handle_notification(notification_type: str, payload: dict):
    if notification_type == "health_check":
        # Service health check failed
        if payload.get("status") == "unhealthy":
            # Trigger self-healing
            await healing_graph.ainvoke({
                "detected_errors": [{
                    "service_endpoint": payload.get("service_endpoint"),
                    "error_type": "service_unhealthy",
                    "severity": "critical",
                }],
            })
```

**2. Error Notifications:**

```python
# Сервіси відправляють помилки через Admin API
await admin_client.detect_errors()

# Або через webhook/event system
await notification_handler.handle_notification(
    notification_type="error",
    payload={
        "service_endpoint": "router.contextunity.ts.net:50051",
        "error": {
            "type": "connection_timeout",
            "severity": "high",
        },
    },
)
```

**3. Agent Status Notifications:**

```python
# Перевірка статусу агента
agent_status = await check_agent_status("dispatcher")
if agent_status.get("status") == "unhealthy":
    # Trigger self-healing
    await healing_graph.ainvoke({
        "agent_id": "dispatcher",
    })
```

### Scheduled Health Checks

```python
# contextworker/src/contextworker/agents/healing_agent.py

class HealingAgent(BaseAgent):
    """Agent that runs periodic health checks and triggers self-healing."""
    
    def run(self):
        while self._running:
            # Check all services every 5 minutes
            health_result = await admin_client.get_service_health()
            
            # Detect errors
            errors = await error_detector.detect_all()
            
            if errors:
                # Trigger self-healing
                healing_graph = build_self_healing_graph()
                await healing_graph.ainvoke({
                    "detected_errors": errors,
                })
            
            await asyncio.sleep(300)  # 5 minutes
```

## Інструменти для Self-Healing в графі

### Доступні Tools

**1. check_agent_status**
- Перевірка стану агента
- Повертає: status, error_count, last_activity

**2. analyze_error**
- Аналіз помилки та отримання рекомендацій
- Повертає: errors, recommendations з available tools

**3. restart_service**
- Перезапуск сервісу (через k8s API)
- Повертає: success, action taken

**4. scale_service**
- Масштабування сервісу (через k8s API)
- Повертає: success, new replica count

**5. get_service_logs**
- Отримання логів сервісу
- Повертає: logs, error (якщо є)

**6. fix_code_error**
- Автоматичне виправлення помилки в коді
- Повертає: success, updated_code, explanation

**7. evaluate_healing_result**
- Оцінка результату healing дії
- Повертає: success, recommendations, current_status

**8. orchestrate_agents**
- Оркестрація агентів (restart, pause, resume)
- Повертає: results для кожного агента

## Детальний Flow Self-Healing

### Повний Flow

```
1. check_agent_status (optional)
   ↓
2. detect_errors
   ↓
3. analyze_errors
   ↓
4. get_recommendations
   ├─ Аналіз помилок
   ├─ Генерація рекомендацій з available tools
   └─ Пріоритизація (critical → high → medium)
   ↓
5. apply_healing_tool
   ├─ Використання recommended tool
   ├─ Виконання дії (restart, scale, fix_code, etc.)
   └─ Збереження результату
   ↓
6. evaluate_result
   ├─ Перевірка success статусу
   ├─ Health check після healing
   ├─ Генерація recommendations для retry
   └─ Визначення needs_orchestration
   ↓
7. orchestrate (якщо потрібно)
   ├─ Restart агентів для critical errors
   ├─ Pause/resume агентів
   └─ Моніторинг recovery
   ↓
8. report
   └─ Генерація звіту про healing
```

### Приклад виконання

**Сценарій: Service Unhealthy**

```
1. detect_errors → знаходить "router.contextunity.ts.net:50051" unhealthy
   ↓
2. analyze_errors → categorize як critical
   ↓
3. get_recommendations → генерує:
   - restart_service(service_endpoint="router...")
   - get_service_logs(service_endpoint="router...")
   ↓
4. apply_healing_tool → викликає restart_service()
   ↓
5. evaluate_result → перевіряє health після restart
   ├─ Якщо success → report
   └─ Якщо fail → orchestrate або retry
   ↓
6. orchestrate → restart агентів якщо критично
   ↓
7. report → звіт про healing
```

## Оркестрація агентами

### Перезапуск в разі критичної помилки

**orchestrate_agents tool:**

```python
@tool
async def orchestrate_agents(agent_ids: list[str], action: str) -> dict:
    """Orchestrate multiple agents."""
    
    # action може бути: restart, pause, resume
    for agent_id in agent_ids:
        if action == "restart":
            await admin_client.restart_agent(agent_id)
        elif action == "pause":
            await admin_client.pause_agent(agent_id)
        elif action == "resume":
            await admin_client.resume_agent(agent_id)
```

**Використання в self-healing:**

```python
# В evaluate_result_node
if error.get("severity") == "critical":
    needs_orchestration.append({
        "error": error,
        "agent_ids": ["dispatcher", "gardener"],  # Агенти для restart
    })

# В orchestrate_agents_node
result = await orchestrate_tool.ainvoke({
    "agent_ids": ["dispatcher", "gardener"],
    "action": "restart",
})
```

## Можливості редагування коду з автовиправленням

### Code Fixer Tool

**fix_code_error tool:**

```python
@tool
async def fix_code_error(error: str, file_path: str) -> dict:
    """Fix a code error automatically."""
    
    # 1. Читає файл
    # 2. Використовує LLM (через Router) для аналізу помилки
    # 3. Генерує виправлення
    # 4. Застосовує виправлення (з валідацією)
    # 5. Тестує виправлення (якщо можливо)
    # 6. Комітить виправлення (якщо налаштовано)
```

**Інтеграція з Router для LLM:**

```python
# contextunity/src/contextunity/healing/code_fixer.py

class CodeFixer:
    async def fix_error(self, error: str, file_path: str) -> Dict[str, Any]:
        # Використання Router для аналізу помилки
        from contextrouter import invoke_dispatcher
        
        analysis = await invoke_dispatcher(
            messages=[{
                "role": "user",
                "content": f"Analyze this error and suggest fix:\n{error}\n\nFile: {file_path}",
            }],
            session_id=f"code_fix_{file_path}",
            platform="healing",
            allowed_tools=["read_file", "write_file"],  # Тільки file operations
        )
        
        # Застосування виправлення
        # ...
```

## Використання через Dispatcher Agent

### Приклад: Користувач запитує healing

```
Користувач: "Вияви та вилікуй помилки"

Dispatcher Agent:
1. Використовує detect_errors tool
2. Використовує analyze_error tool
3. Використовує apply_healing_tool (через recommendations)
4. Використовує evaluate_healing_result
5. Повертає результат користувачу
```

### Приклад: Автоматичний healing

```
Health Check Agent (кожні 5 хв):
1. Перевіряє всі сервіси
2. Виявляє помилки
3. Викликає self-healing subgraph
4. Моніторить результати
```

## Підсумок

### Як Dispatcher бачить Self-Healing

1. **Через Tools**: Всі self-healing tools автоматично доступні в Dispatcher
2. **Через Subgraph**: Self-healing subgraph може бути викликаний з Dispatcher
3. **Через Notifications**: Сповіщення тригерують self-healing автоматично

### Що викликає реакцію

1. **Health Check Notifications**: Service health check failed
2. **Error Notifications**: Помилки від сервісів
3. **Agent Status Notifications**: Агент unhealthy
4. **Scheduled Checks**: Періодичні перевірки (кожні 5 хв)

### Інструменти для Self-Healing

- **check_agent_status**: Перевірка стану агента
- **analyze_error**: Аналіз помилки з рекомендаціями
- **restart_service**: Перезапуск сервісу
- **scale_service**: Масштабування сервісу
- **get_service_logs**: Отримання логів
- **fix_code_error**: Автовиправлення коду
- **evaluate_healing_result**: Оцінка результату
- **orchestrate_agents**: Оркестрація агентів

### Детальний Flow

1. Перевірка стану агента (optional)
2. Виявлення помилок
3. Аналіз помилок
4. Отримання рекомендацій з available tools
5. Застосування healing tool
6. Оцінка результату
7. Оркестрація агентів (якщо потрібно)
8. Звіт про healing

### Оркестрація агентами

- **Перезапуск**: restart_agent для критичних помилок
- **Pause/Resume**: тимчасове призупинення агентів
- **Моніторинг**: відстеження recovery після orchestration

### Автовиправлення коду

- **Аналіз помилки**: через Router LLM
- **Генерація виправлення**: LLM пропонує fix
- **Застосування**: з валідацією та тестуванням
- **Коміт**: автоматичний коміт (якщо налаштовано)
