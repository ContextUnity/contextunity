# MCP Server & Self-Healing Subgraph для ContextUnity Admin

Детальний план інтеграції MCP сервера для адмін дашборда, self-healing subgraph з автодедекцією помилок та аналітичного агента.

## ContextUnity Admin MCP Server

### Архітектура

```
contextunity/src/contextunity/mcp/
├── server.py              # FastMCP entry point (20+ tools)
└── tools/                 # (опціонально для модульності)
```

### Tools Categories

**1. Service Health (tag: health)**
- `get_service_health` — стан всіх сервісів
- `get_service_metrics` — детальні метрики сервісу
- `check_service_connectivity` — тест підключення

**2. Memory Statistics (tag: memory)**
- `get_memory_stats` — статистика всіх 5 рівнів пам'яті
- `get_memory_layer_stats` — статистика конкретного рівня
- `get_memory_usage` — breakdown використання пам'яті

**3. Agent Management (tag: agents)**
- `list_agents` — список агентів з правами
- `get_agent_config` — конфігурація агента
- `update_agent_permissions` — оновлення прав
- `get_agent_activity` — активність агента

**4. Trace Management (tag: traces)**
- `get_trace_details` — деталі trace
- `search_traces` — пошук trace
- `get_trace_chain_of_thought` — chain of thought

**5. Analytics (tag: analytics)**
- `get_system_analytics` — системна аналітика
- `get_error_analytics` — статистика помилок
- `get_performance_analytics` — метрики продуктивності

**6. Self-Healing (tag: healing)**
- `detect_errors` — виявлення помилок
- `heal_service` — спроба вилікувати сервіс
- `get_healing_status` — статус healing операцій

### Використання

**stdio (для Cursor/Antigravity/Claude Desktop):**
```bash
uv run python -m contextunity.mcp.server
```

**SSE (для web клієнтів):**
```bash
uv run python -m contextunity.mcp.server --sse --port 8101
```

**Конфігурація для Cursor:**
```json
{
  "mcpServers": {
    "contextunity-admin": {
      "command": "uv",
      "args": ["run", "python", "-m", "contextunity.mcp.server"],
      "cwd": "/path/to/contextunity"
    }
  }
}
```

## Self-Healing Subgraph

### Архітектура

```
contextrouter/src/contextrouter/cortex/graphs/self_healing/
├── graph.py          # Self-healing subgraph
└── state.py          # SelfHealingState
```

### Flow

```
detect_errors → analyze_errors → heal_critical → heal_high → report → END
```

### Nodes

1. **detect_errors_node**: Виявлення помилок через ErrorDetector
2. **analyze_errors_node**: Аналіз помилок та пріоритизація
3. **heal_critical_node**: Спроба вилікувати критичні помилки
4. **heal_high_node**: Спроба вилікувати high-severity помилки
5. **report_node**: Генерація звіту про healing

### Error Detection

**ErrorDetector** виявляє:
- Unhealthy services (critical)
- Degraded services (high)
- High latency (medium)
- High error rates (high/medium)

**Error Patterns:**
- By service
- By type
- By severity

### Service Healing

**ServiceHealer** намагається:
- Перевірити connectivity
- Перевірити health status
- Моніторити recovery

**Примітка:** Фактичний restart сервісів потребує k8s API або іншого механізму оркестрації.

## Analytics Agent Subgraph

### Архітектура

```
contextrouter/src/contextrouter/cortex/graphs/analytics/
├── graph.py          # Analytics subgraph
└── state.py          # AnalyticsState
```

### Flow

```
collect_metrics → analyze_metrics → generate_report → END
```

### Nodes

1. **collect_metrics_node**: Збір метрик з усіх сервісів
2. **analyze_metrics_node**: Аналіз метрик та виявлення аномалій
3. **generate_report_node**: Генерація аналітичного звіту

### Analytics Capabilities

**Trends Analysis:**
- Request rate trends
- Error rate trends
- Latency trends

**Anomaly Detection:**
- Error rate spikes
- High latency
- Service degradation

**Insights Generation:**
- Trend insights
- Anomaly insights
- Recommendations

## Інтеграція з Dispatcher Graph

### Self-Healing як Subgraph

```python
# contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/builder.py

from contextrouter.cortex.graphs.self_healing import build_self_healing_graph

def build_dispatcher_graph():
    workflow = StateGraph(DispatcherState)
    
    # ... existing nodes ...
    
    # Add self-healing subgraph
    workflow.add_node("self_healing", build_self_healing_graph())
    
    # Conditional edge to self-healing
    workflow.add_conditional_edges(
        "agent",
        _should_heal,
        {
            "self_healing": "self_healing",
            "tools": "tools",
            "end": END,
        },
    )
    
    workflow.add_edge("self_healing", "agent")
    
    return workflow
```

### Analytics як Subgraph

```python
# contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/builder.py

from contextrouter.cortex.graphs.analytics import build_analytics_graph

def build_dispatcher_graph():
    workflow = StateGraph(DispatcherState)
    
    # ... existing nodes ...
    
    # Add analytics subgraph
    workflow.add_node("analytics", build_analytics_graph())
    
    # Conditional edge to analytics
    workflow.add_conditional_edges(
        "agent",
        _should_analyze,
        {
            "analytics": "analytics",
            "tools": "tools",
            "end": END,
        },
    )
    
    workflow.add_edge("analytics", "agent")
    
    return workflow
```

## Використання через MCP

### Приклад використання в Cursor

```
Користувач: "Покажи стан всіх сервісів"

AI використовує MCP tool:
- get_service_health()

Відповідь:
- Router: healthy (45ms)
- Brain: healthy (12ms)
- Worker: degraded (234ms)
- Commerce: healthy (67ms)
```

### Приклад Self-Healing

```
Користувач: "Вияви та вилікуй помилки"

AI використовує MCP tools:
1. detect_errors()
2. heal_service() для кожного виявленого сервісу
3. get_healing_status()

Відповідь:
- Виявлено 2 помилки
- Worker: degraded → healing attempted
- Commerce: high latency → monitoring
```

### Приклад Analytics

```
Користувач: "Покажи аналітику за останні 24 години"

AI використовує MCP tools:
1. get_system_analytics(hours=24)
2. get_error_analytics(hours=24)
3. get_performance_analytics(hours=24)

Відповідь:
- Total requests: 12,345
- Error rate: 0.5%
- Avg latency: 123ms
- Anomalies: 2 (error spike at 14:00)
```

## Автоматичний Self-Healing

### Scheduled Healing

```python
# contextworker/src/contextworker/agents/healing_agent.py

from contextrouter.cortex.graphs.self_healing import build_self_healing_graph

class HealingAgent(BaseAgent):
    """Agent that runs self-healing periodically."""
    
    def run(self):
        graph = build_self_healing_graph()
        
        while self._running:
            # Run healing every 5 minutes
            result = await graph.ainvoke({})
            
            # Log results
            logger.info(f"Healing completed: {result.get('healing_report')}")
            
            await asyncio.sleep(300)  # 5 minutes
```

### Triggered Healing

```python
# contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/builder.py

async def agent_node(state: DispatcherState) -> dict[str, Any]:
    """Agent node with automatic healing trigger."""
    
    # ... existing agent logic ...
    
    # Check for errors
    if state.get("error_detected"):
        # Trigger self-healing
        return {
            "next_action": "self_healing",
            "error_detected": True,
        }
    
    return {}
```

## Підсумок

### MCP Server для Admin Dashboard

- **20+ tools** для адміністрації ContextUnity
- **6 категорій**: health, memory, agents, traces, analytics, healing
- **Доступ через**: stdio (Cursor/Antigravity) або SSE (web)

### Self-Healing Subgraph

- **Автоматичне виявлення помилок** через ErrorDetector
- **Автоматичне healing** через ServiceHealer
- **Пріоритизація**: critical → high → medium
- **Звітування** про результати healing

### Analytics Agent

- **Збір метрик** з усіх сервісів
- **Аналіз трендів** та виявлення аномалій
- **Генерація insights** та рекомендацій
- **Comprehensive reports**

### Інтеграція

- **Self-healing** інтегрований в Dispatcher Graph
- **Analytics** інтегрований в Dispatcher Graph
- **MCP tools** доступні через Cursor/Antigravity
- **Автоматичний healing** через HealingAgent (Temporal)
