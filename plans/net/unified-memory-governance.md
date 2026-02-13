# Unified Memory Governance & Administration

Детальний план управління 5-рівневою пам'яттю, правами агентів, зонами відповідальності та адміністративним API з дашбордом.

## 5-рівнева пам'ять ContextBrain

### Архітектура пам'яті

```
┌─────────────────────────────────────────────────────────────┐
│              ContextBrain (5-Layer Memory)                 │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  1. Semantic Memory (Postgres, pgvector)                   │
│     └─ knowledge_nodes, knowledge_edges                    │
│     └─ Стабільні знання про світ/підприємство             │
│                                                             │
│  2. Episodic Memory / Journal (Postgres, pgvector)         │
│     └─ episodic_events                                     │
│     └─ "Що сталося недавно?" per user + session           │
│     └─ Retention: 30 днів                                  │
│                                                             │
│  3. Entity Memory / Profile (Postgres)                     │
│     └─ user_facts                                          │
│     └─ Постійні факти про користувача                     │
│     └─ Confidence + provenance                            │
│                                                             │
│  4. Procedural Memory / Tool Registry (Postgres, pgvector) │
│     └─ tool_registry                                       │
│     └─ Динамічний пошук релевантних тулзів                │
│                                                             │
│  5. Working Memory / Hot State (Redis)                      │
│     └─ LangGraph checkpointing (StateSnapshot)            │
│     └─ Швидкий mutable state для поточного thread         │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### Координація пам'яті між сервісами

**Всі сервіси використовують ContextBrain для узгодження пам'яті:**

```
Router → Brain: Semantic search, episodic memory, tool registry
Commerce → Brain: Taxonomy, product classification, KG relations
Worker → Brain: Workflow state, episodic events
Projects → Brain: User facts, session memory
```

**Trace coordination через ContextUnit:**

```python
# Кожен ContextUnit має trace_id для distributed tracing
unit = ContextUnit(
    unit_id=uuid4(),
    trace_id=uuid4(),  # Один trace_id для всієї операції
    parent_unit_id=None,  # Опціонально для parent-child
    provenance=["router:start", "commerce:enrich", "brain:query"],
    chain_of_thought=[
        CotStep(agent="router", action="route", status="success"),
        CotStep(agent="commerce", action="enrich", status="success"),
    ],
)
```

## Налаштування прав для агентів через ContextUnity

### Система прав на основі ContextToken

```python
# contextunity/src/contextunity/governance/permissions.py

from contextcore import ContextToken, SecurityScopes
from typing import Dict, List, Optional
from enum import Enum

class AgentRole(Enum):
    """Ролі агентів в системі."""
    ADMIN = "admin"
    OPERATOR = "operator"
    ANALYST = "analyst"
    VIEWER = "viewer"
    AGENT = "agent"  # AI агент

class ServicePermission(Enum):
    """Права для сервісів."""
    # Router
    ROUTER_EXECUTE = "router:execute"
    ROUTER_STREAM = "router:stream"
    ROUTER_ADMIN = "router:admin"
    
    # Brain
    BRAIN_READ = "brain:read"
    BRAIN_WRITE = "brain:write"
    BRAIN_ADMIN = "brain:admin"
    
    # Commerce
    COMMERCE_ENRICH = "commerce:enrich"
    COMMERCE_MATCH = "commerce:match"
    COMMERCE_GENERATE = "commerce:generate"
    COMMERCE_SYNC = "commerce:sync"
    COMMERCE_ADMIN = "commerce:admin"
    
    # Worker
    WORKER_EXECUTE = "worker:execute"
    WORKER_DEPLOY = "worker:deploy"
    WORKER_ADMIN = "worker:admin"
    
    # Memory
    MEMORY_READ = "memory:read"
    MEMORY_WRITE = "memory:write"
    MEMORY_ADMIN = "memory:admin"

class AgentPermissionConfig:
    """Конфігурація прав для агентів."""
    
    def __init__(
        self,
        agent_id: str,
        agent_name: str,
        service: str,  # "router", "commerce", "worker"
        role: AgentRole,
        permissions: List[ServicePermission],
        tenant_id: Optional[str] = None,
        allowed_tools: Optional[List[str]] = None,
        denied_tools: Optional[List[str]] = None,
    ):
        self.agent_id = agent_id
        self.agent_name = agent_name
        self.service = service
        self.role = role
        self.permissions = permissions
        self.tenant_id = tenant_id
        self.allowed_tools = allowed_tools or []
        self.denied_tools = denied_tools or []
    
    def to_context_token(self) -> ContextToken:
        """Створює ContextToken з правами агента."""
        permission_strings = [p.value for p in self.permissions]
        
        return ContextToken(
            token_id=f"agent:{self.agent_id}",
            permissions=tuple(permission_strings),
            exp_unix=None,  # Агенти не мають expiration
        )
    
    def to_security_scopes(self) -> SecurityScopes:
        """Створює SecurityScopes для агента."""
        read_perms = [p.value for p in self.permissions if ":read" in p.value or ":execute" in p.value]
        write_perms = [p.value for p in self.permissions if ":write" in p.value]
        
        return SecurityScopes(
            read=read_perms,
            write=write_perms,
        )

# Predefined agent roles
AGENT_ROLES = {
    AgentRole.ADMIN: [
        ServicePermission.ROUTER_ADMIN,
        ServicePermission.BRAIN_ADMIN,
        ServicePermission.COMMERCE_ADMIN,
        ServicePermission.WORKER_ADMIN,
        ServicePermission.MEMORY_ADMIN,
    ],
    AgentRole.OPERATOR: [
        ServicePermission.ROUTER_EXECUTE,
        ServicePermission.BRAIN_READ,
        ServicePermission.BRAIN_WRITE,
        ServicePermission.COMMERCE_ENRICH,
        ServicePermission.COMMERCE_MATCH,
        ServicePermission.WORKER_EXECUTE,
        ServicePermission.MEMORY_READ,
        ServicePermission.MEMORY_WRITE,
    ],
    AgentRole.ANALYST: [
        ServicePermission.ROUTER_EXECUTE,
        ServicePermission.BRAIN_READ,
        ServicePermission.COMMERCE_ENRICH,
        ServicePermission.MEMORY_READ,
    ],
    AgentRole.VIEWER: [
        ServicePermission.BRAIN_READ,
        ServicePermission.MEMORY_READ,
    ],
    AgentRole.AGENT: [
        ServicePermission.ROUTER_EXECUTE,
        ServicePermission.BRAIN_READ,
        ServicePermission.MEMORY_READ,
        ServicePermission.MEMORY_WRITE,
    ],
}
```

### Реєстр агентів та їх прав

```python
# contextunity/src/contextunity/governance/agent_registry.py

from typing import Dict, Optional
from contextunity.governance.permissions import AgentPermissionConfig, AgentRole

class AgentRegistry:
    """Реєстр агентів та їх прав."""
    
    def __init__(self):
        self._agents: Dict[str, AgentPermissionConfig] = {}
    
    def register_agent(self, config: AgentPermissionConfig):
        """Реєстрація агента з правами."""
        self._agents[config.agent_id] = config
    
    def get_agent_config(self, agent_id: str) -> Optional[AgentPermissionConfig]:
        """Отримати конфігурацію агента."""
        return self._agents.get(agent_id)
    
    def list_agents(self, service: Optional[str] = None) -> List[AgentPermissionConfig]:
        """Список агентів (опціонально фільтр по сервісу)."""
        if service:
            return [a for a in self._agents.values() if a.service == service]
        return list(self._agents.values())
    
    def update_agent_permissions(
        self,
        agent_id: str,
        permissions: List[ServicePermission],
    ):
        """Оновити права агента."""
        if agent_id not in self._agents:
            raise ValueError(f"Agent {agent_id} not found")
        
        self._agents[agent_id].permissions = permissions
    
    def update_agent_tools(
        self,
        agent_id: str,
        allowed_tools: Optional[List[str]] = None,
        denied_tools: Optional[List[str]] = None,
    ):
        """Оновити список дозволених/заборонених тулзів для агента."""
        if agent_id not in self._agents:
            raise ValueError(f"Agent {agent_id} not found")
        
        if allowed_tools is not None:
            self._agents[agent_id].allowed_tools = allowed_tools
        if denied_tools is not None:
            self._agents[agent_id].denied_tools = denied_tools

# Global registry
agent_registry = AgentRegistry()
```

## Зони відповідальності та конфігурації для кожного сервісу

### ContextRouter

**Зона відповідальності:**
- Оркестрація AI агентів
- Маршрутизація запитів до тулзів
- Управління Dispatcher Graph
- Координація з Brain для RAG

**Конфігурація:**
```python
# contextrouter/config/agent_permissions.toml

[router.dispatcher]
agent_id = "dispatcher"
agent_name = "Dispatcher Agent"
role = "agent"
permissions = [
    "router:execute",
    "brain:read",
    "memory:read",
    "memory:write",
]
allowed_tools = ["*"]  # Всі тулзи
denied_tools = []

[router.gardener]
agent_id = "gardener"
agent_name = "Gardener Agent"
role = "agent"
permissions = [
    "router:execute",
    "brain:read",
    "brain:write",
    "commerce:enrich",
    "memory:read",
    "memory:write",
]
allowed_tools = [
    "enrich_products",
    "query_memory",
    "upsert_knowledge",
    "create_kg_relation",
]
denied_tools = ["web_search", "file_write"]

[router.matcher]
agent_id = "matcher"
agent_name = "Matcher Agent"
role = "agent"
permissions = [
    "router:execute",
    "brain:read",
    "commerce:match",
    "memory:read",
]
allowed_tools = [
    "match_products",
    "query_memory",
]
denied_tools = []
```

### ContextCommerce

**Зона відповідальності:**
- Управління каталогом товарів
- Обогащення товарів (Gardener)
- Матчинг товарів (Matcher)
- Генерація контенту (Lexicon)
- Синхронізація з Horoshop

**Конфігурація:**
```python
# contextcommerce/config/agent_permissions.toml

[commerce.gardener]
agent_id = "commerce_gardener"
agent_name = "Commerce Gardener"
role = "agent"
permissions = [
    "commerce:enrich",
    "brain:read",
    "brain:write",
    "memory:read",
    "memory:write",
]
allowed_tools = [
    "enrich_products",
    "query_memory",
    "upsert_knowledge",
]
tenant_id = "traverse"

[commerce.matcher]
agent_id = "commerce_matcher"
agent_name = "Commerce Matcher"
role = "agent"
permissions = [
    "commerce:match",
    "brain:read",
    "memory:read",
]
allowed_tools = [
    "match_products",
    "query_memory",
]
tenant_id = "traverse"

[commerce.lexicon]
agent_id = "commerce_lexicon"
agent_name = "Commerce Lexicon"
role = "agent"
permissions = [
    "commerce:generate",
    "brain:read",
    "memory:read",
]
allowed_tools = [
    "generate_content",
    "query_memory",
]
tenant_id = "traverse"
```

### ContextWorker

**Зона відповідальності:**
- Виконання Temporal workflows
- Виконання коду в Docker/k3s/Pulumi
- Управління середовищами виконання

**Конфігурація:**
```python
# contextworker/config/agent_permissions.toml

[worker.executor]
agent_id = "worker_executor"
agent_name = "Worker Executor"
role = "agent"
permissions = [
    "worker:execute",
    "worker:deploy",
    "memory:read",
    "memory:write",
]
allowed_tools = [
    "execute_in_docker",
    "execute_in_k3s",
    "run_temporal_workflow",
    "deploy_via_pulumi",
]
denied_tools = []
```

### ContextBrain

**Зона відповідальності:**
- Управління 5-рівневою пам'яттю
- Semantic search та RAG
- Knowledge Graph
- Taxonomy management
- Episodic memory

**Конфігурація:**
```python
# contextbrain/config/agent_permissions.toml

[brain.memory_manager]
agent_id = "brain_memory"
agent_name = "Brain Memory Manager"
role = "agent"
permissions = [
    "brain:read",
    "brain:write",
    "memory:read",
    "memory:write",
    "memory:admin",
]
allowed_tools = [
    "query_memory",
    "upsert_knowledge",
    "add_episode",
    "upsert_fact",
    "get_taxonomy",
]
denied_tools = []
```

## Адміністративний API для станів сервісів та пам'яті

### ContextUnity Admin API

```python
# contextunity/src/contextunity/api/admin_service.py

import grpc
import logging
from contextcore import ContextUnit, admin_pb2_grpc, admin_pb2
from contextunity.governance.agent_registry import agent_registry
from contextunity.monitoring.service_health import ServiceHealthMonitor
from contextunity.monitoring.memory_stats import MemoryStatsCollector

logger = logging.getLogger(__name__)


class AdminService(admin_pb2_grpc.AdminServiceServicer):
    """Адміністративний сервіс для управління ContextUnity."""
    
    def __init__(self):
        self.health_monitor = ServiceHealthMonitor()
        self.memory_stats = MemoryStatsCollector()
    
    async def GetServiceHealth(self, request, context):
        """Отримати стан всіх сервісів."""
        unit = ContextUnit.from_protobuf(request)
        
        services = [
            "router.contextunity.ts.net:50051",
            "brain.contextunity.ts.net:50051",
            "worker.contextunity.ts.net:50054",
            "commerce.contextunity.ts.net:50055",
            "shield.contextunity.ts.net:50052",
            "zero.contextunity.ts.net:50053",
        ]
        
        health_status = {}
        for service_endpoint in services:
            health = await self.health_monitor.check_service(service_endpoint)
            health_status[service_endpoint] = {
                "status": health.status,
                "latency_ms": health.latency_ms,
                "version": health.version,
                "uptime_seconds": health.uptime_seconds,
                "last_check": health.last_check.isoformat(),
            }
        
        response_unit = ContextUnit(
            payload={
                "services": health_status,
                "timestamp": datetime.now().isoformat(),
            },
            provenance=["unity:admin"],
        )
        
        return response_unit.to_protobuf()
    
    async def GetMemoryStats(self, request, context):
        """Отримати статистику пам'яті."""
        unit = ContextUnit.from_protobuf(request)
        tenant_id = unit.payload.get("tenant_id")
        
        stats = await self.memory_stats.collect(tenant_id=tenant_id)
        
        response_unit = ContextUnit(
            payload=stats,
            provenance=["unity:admin"],
        )
        
        return response_unit.to_protobuf()
    
    async def ListAgents(self, request, context):
        """Список всіх агентів з їх правами."""
        unit = ContextUnit.from_protobuf(request)
        service = unit.payload.get("service")  # Опціонально фільтр
        
        agents = agent_registry.list_agents(service=service)
        
        agents_data = []
        for agent in agents:
            agents_data.append({
                "agent_id": agent.agent_id,
                "agent_name": agent.agent_name,
                "service": agent.service,
                "role": agent.role.value,
                "permissions": [p.value for p in agent.permissions],
                "tenant_id": agent.tenant_id,
                "allowed_tools": agent.allowed_tools,
                "denied_tools": agent.denied_tools,
            })
        
        response_unit = ContextUnit(
            payload={"agents": agents_data},
            provenance=["unity:admin"],
        )
        
        return response_unit.to_protobuf()
    
    async def UpdateAgentPermissions(self, request, context):
        """Оновити права агента."""
        unit = ContextUnit.from_protobuf(request)
        
        agent_id = unit.payload.get("agent_id")
        permissions = unit.payload.get("permissions", [])
        
        # Конвертація строк в ServicePermission
        from contextunity.governance.permissions import ServicePermission
        
        permission_objs = [ServicePermission(p) for p in permissions]
        
        agent_registry.update_agent_permissions(
            agent_id=agent_id,
            permissions=permission_objs,
        )
        
        response_unit = ContextUnit(
            payload={"success": True, "agent_id": agent_id},
            provenance=["unity:admin"],
        )
        
        return response_unit.to_protobuf()
    
    async def GetTraceDetails(self, request, context):
        """Отримати деталі trace через всі сервіси."""
        unit = ContextUnit.from_protobuf(request)
        trace_id = unit.payload.get("trace_id")
        
        # Збір trace з усіх сервісів
        trace_details = await self._collect_trace(trace_id)
        
        response_unit = ContextUnit(
            payload=trace_details,
            provenance=["unity:admin"],
        )
        
        return response_unit.to_protobuf()
    
    async def _collect_trace(self, trace_id: str) -> dict:
        """Зібрати trace з усіх сервісів."""
        # Запит до Brain для episodic memory
        # Запит до Router для chain_of_thought
        # Запит до Worker для workflow execution
        # ...
        
        return {
            "trace_id": trace_id,
            "units": [...],
            "chain_of_thought": [...],
            "memory_access": [...],
        }
```

### Service Health Monitor

```python
# contextunity/src/contextunity/monitoring/service_health.py

import asyncio
import time
import grpc
from typing import Dict, Optional
from dataclasses import dataclass
from contextcore import health_pb2_grpc, health_pb2

@dataclass
class ServiceHealth:
    """Стан сервісу."""
    status: str  # "healthy", "degraded", "unhealthy"
    latency_ms: float
    version: Optional[str] = None
    uptime_seconds: Optional[float] = None
    last_check: Optional[time.time] = None

class ServiceHealthMonitor:
    """Моніторинг стану сервісів."""
    
    async def check_service(self, endpoint: str) -> ServiceHealth:
        """Перевірити стан сервісу."""
        try:
            start_time = time.time()
            
            async with grpc.aio.insecure_channel(endpoint) as channel:
                stub = health_pb2_grpc.HealthStub(channel)
                
                request = health_pb2.HealthCheckRequest()
                response = await stub.Check(request, timeout=5.0)
                
                latency_ms = (time.time() - start_time) * 1000
                
                return ServiceHealth(
                    status=response.status.name.lower(),
                    latency_ms=latency_ms,
                    version=response.version if hasattr(response, "version") else None,
                    last_check=time.time(),
                )
        except Exception as e:
            logger.error(f"Health check failed for {endpoint}: {e}")
            return ServiceHealth(
                status="unhealthy",
                latency_ms=0.0,
                last_check=time.time(),
            )
    
    async def check_all_services(self) -> Dict[str, ServiceHealth]:
        """Перевірити всі сервіси."""
        services = [
            "router.contextunity.ts.net:50051",
            "brain.contextunity.ts.net:50051",
            "worker.contextunity.ts.net:50054",
            "commerce.contextunity.ts.net:50055",
            "shield.contextunity.ts.net:50052",
            "zero.contextunity.ts.net:50053",
        ]
        
        tasks = [self.check_service(endpoint) for endpoint in services]
        results = await asyncio.gather(*tasks)
        
        return dict(zip(services, results))
```

### Memory Stats Collector

```python
# contextunity/src/contextunity/monitoring/memory_stats.py

import asyncio
from typing import Dict, Optional
from contextcore import BrainClient

class MemoryStatsCollector:
    """Збір статистики пам'яті з Brain."""
    
    def __init__(self):
        self.brain_client = BrainClient(
            endpoint="brain.contextunity.ts.net:50051",
            mode="grpc",
        )
    
    async def collect(self, tenant_id: Optional[str] = None) -> dict:
        """Зібрати статистику пам'яті."""
        
        # Запит до Brain для статистики
        stats = {
            "semantic_memory": {
                "total_nodes": await self._count_knowledge_nodes(tenant_id),
                "total_edges": await self._count_knowledge_edges(tenant_id),
            },
            "episodic_memory": {
                "total_episodes": await self._count_episodes(tenant_id),
                "recent_episodes_24h": await self._count_recent_episodes(tenant_id, hours=24),
            },
            "entity_memory": {
                "total_facts": await self._count_facts(tenant_id),
            },
            "procedural_memory": {
                "total_tools": await self._count_tools(),
            },
            "working_memory": {
                "active_sessions": await self._count_active_sessions(tenant_id),
                "redis_memory_mb": await self._get_redis_memory(),
            },
        }
        
        return stats
    
    async def _count_knowledge_nodes(self, tenant_id: Optional[str]) -> int:
        """Підрахунок knowledge nodes."""
        # Запит до Brain
        ...
    
    async def _count_episodes(self, tenant_id: Optional[str]) -> int:
        """Підрахунок episodes."""
        # Запит до Brain
        ...
```

## ContextUnity Dashboard

### Архітектура дашборда

```python
# contextunity/dashboard/src/dashboard/app.py

from fastapi import FastAPI, WebSocket
from fastapi.responses import HTMLResponse
from contextunity.api.admin_client import AdminClient

app = FastAPI(title="ContextUnity Dashboard")

admin_client = AdminClient(
    endpoint="unity.contextunity.ts.net:50056",
    mode="grpc",
)

@app.get("/", response_class=HTMLResponse)
async def dashboard():
    """Головна сторінка дашборда."""
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <title>ContextUnity Dashboard</title>
        <script src="/static/dashboard.js"></script>
    </head>
    <body>
        <div id="dashboard">
            <!-- React/Vue компоненти -->
        </div>
    </body>
    </html>
    """

@app.get("/api/services/health")
async def get_services_health():
    """API для стану сервісів."""
    result = await admin_client.get_service_health()
    return result.payload

@app.get("/api/memory/stats")
async def get_memory_stats(tenant_id: Optional[str] = None):
    """API для статистики пам'яті."""
    result = await admin_client.get_memory_stats(tenant_id=tenant_id)
    return result.payload

@app.get("/api/agents")
async def list_agents(service: Optional[str] = None):
    """API для списку агентів."""
    result = await admin_client.list_agents(service=service)
    return result.payload

@app.put("/api/agents/{agent_id}/permissions")
async def update_agent_permissions(agent_id: str, permissions: List[str]):
    """API для оновлення прав агента."""
    result = await admin_client.update_agent_permissions(
        agent_id=agent_id,
        permissions=permissions,
    )
    return result.payload

@app.get("/api/traces/{trace_id}")
async def get_trace_details(trace_id: str):
    """API для деталей trace."""
    result = await admin_client.get_trace_details(trace_id=trace_id)
    return result.payload
```

### Компоненти дашборда

**1. Service Health Panel**
- Стан всіх сервісів (Router, Brain, Worker, Commerce, Shield, Zero)
- Latency, uptime, version
- Real-time оновлення через WebSocket

**2. Memory Statistics**
- Статистика по кожному рівню пам'яті:
  - Semantic Memory: кількість nodes/edges
  - Episodic Memory: кількість episodes, retention
  - Entity Memory: кількість facts
  - Procedural Memory: кількість tools
  - Working Memory: active sessions, Redis memory

**3. Agent Management**
- Список всіх агентів з правами
- Фільтр по сервісу/ролі
- Редагування прав агентів
- Дозволені/заборонені тулзи

**4. Trace Viewer**
- Перегляд trace через всі сервіси
- Chain of Thought visualization
- Memory access log
- Performance metrics

**5. Configuration Management**
- Конфігурація сервісів
- Environment variables
- Feature flags

## gRPC Admin Service

### Proto Definition

```protobuf
// contextcore/protos/admin.proto

syntax = "proto3";

package contextunity;

import "context_unit.proto";

service AdminService {
    // Service Health
    rpc GetServiceHealth(contextcore.ContextUnit) returns (contextcore.ContextUnit);
    
    // Memory Statistics
    rpc GetMemoryStats(contextcore.ContextUnit) returns (contextcore.ContextUnit);
    
    // Agent Management
    rpc ListAgents(contextcore.ContextUnit) returns (contextcore.ContextUnit);
    rpc GetAgentConfig(contextcore.ContextUnit) returns (contextcore.ContextUnit);
    rpc UpdateAgentPermissions(contextcore.ContextUnit) returns (contextcore.ContextUnit);
    rpc UpdateAgentTools(contextcore.ContextUnit) returns (contextcore.ContextUnit);
    
    // Trace Management
    rpc GetTraceDetails(contextcore.ContextUnit) returns (contextcore.ContextUnit);
    rpc ListTraces(contextcore.ContextUnit) returns (contextcore.ContextUnit);
    
    // Configuration
    rpc GetServiceConfig(contextcore.ContextUnit) returns (contextcore.ContextUnit);
    rpc UpdateServiceConfig(contextcore.ContextUnit) returns (contextcore.ContextUnit);
}
```

## Інтеграція з сервісами

### Router інтегрує права агентів

```python
# contextrouter/src/contextrouter/core/agent_auth.py

from contextunity.governance.agent_registry import agent_registry
from contextcore import ContextToken, SecurityScopes

class AgentAuth:
    """Автентифікація та авторизація агентів."""
    
    @staticmethod
    def get_agent_token(agent_id: str) -> ContextToken:
        """Отримати ContextToken для агента."""
        config = agent_registry.get_agent_config(agent_id)
        if not config:
            raise ValueError(f"Agent {agent_id} not found")
        
        return config.to_context_token()
    
    @staticmethod
    def get_agent_security_scopes(agent_id: str) -> SecurityScopes:
        """Отримати SecurityScopes для агента."""
        config = agent_registry.get_agent_config(agent_id)
        if not config:
            raise ValueError(f"Agent {agent_id} not found")
        
        return config.to_security_scopes()
    
    @staticmethod
    def get_agent_tools(agent_id: str) -> tuple[list[str], list[str]]:
        """Отримати дозволені/заборонені тулзи для агента."""
        config = agent_registry.get_agent_config(agent_id)
        if not config:
            return ([], [])
        
        return (config.allowed_tools, config.denied_tools)

# Використання в Dispatcher Graph
async def agent_node(state: DispatcherState) -> dict[str, Any]:
    """LLM reasoning node з правами агента."""
    
    # Отримання agent_id з state
    agent_id = state.get("agent_id", "dispatcher")
    
    # Отримання прав агента
    token = AgentAuth.get_agent_token(agent_id)
    scopes = AgentAuth.get_agent_security_scopes(agent_id)
    allowed_tools, denied_tools = AgentAuth.get_agent_tools(agent_id)
    
    # Використання прав при виклику
    ...
```

### Brain інтегрує права для пам'яті

```python
# contextbrain/src/contextbrain/service/handlers/memory.py

from contextunity.governance.agent_registry import agent_registry
from contextcore import ContextToken

@grpc_error_handler
async def AddEpisode(self, request, context):
    """Persist episode з перевіркою прав."""
    unit = parse_unit(request)
    token = extract_token_from_context(context)
    
    # Перевірка прав через agent_registry
    agent_id = unit.payload.get("agent_id")
    if agent_id:
        agent_config = agent_registry.get_agent_config(agent_id)
        if not agent_config:
            raise PermissionError(f"Agent {agent_id} not found")
        
        # Перевірка права на запис пам'яті
        if not agent_config.has_permission("memory:write"):
            raise PermissionError(f"Agent {agent_id} lacks memory:write permission")
    
    # Запис episode
    await self.storage.add_episode(...)
```

## Pulumi деплой ContextUnity Admin

```python
# contextworkshop/cicd/proxmox-k8s/modules/infrastructure.py

def deploy_contextunity_admin(
    k8s_provider,
    tailscale_config,
    environment: str,
    version: str,
):
    """Деплой ContextUnity Admin Service."""
    
    image_tag = "dev-latest" if environment == "dev" else version
    
    deployment = k8s.apps.v1.Deployment(
        f"contextunity-admin-{environment}",
        metadata={
            "namespace": f"contextunity-{environment}",
            "name": "contextunity-admin",
        },
        spec={
            "replicas": 2 if environment == "prod" else 1,
            "template": {
                "spec": {
                    "containers": [{
                        "name": "admin",
                        "image": f"contextunity/admin:{image_tag}",
                        "env": [
                            {"name": "ENVIRONMENT", "value": environment},
                            {"name": "ADMIN_GRPC_PORT", "value": "50056"},
                            {"name": "TAILSCALE_HOSTNAME", 
                             "value": f"unity-{environment}.contextunity.ts.net"},
                            # Endpoints для моніторингу
                            {"name": "ROUTER_ENDPOINT", 
                             "value": f"router-{environment}.contextunity.ts.net:50051"},
                            {"name": "BRAIN_ENDPOINT", 
                             "value": f"brain-{environment}.contextunity.ts.net:50051"},
                            {"name": "WORKER_ENDPOINT", 
                             "value": f"worker-{environment}.contextunity.ts.net:50054"},
                            {"name": "COMMERCE_ENDPOINT", 
                             "value": f"commerce-{environment}.contextunity.ts.net:50055"},
                        ],
                    }],
                },
            },
        },
        opts=pulumi.ResourceOptions(provider=k8s_provider),
    )
    
    return deployment
```

## Детальна реалізація ContextUnity Dashboard

### Frontend Architecture

```typescript
// contextunity/dashboard/src/components/ServiceHealthPanel.tsx

import React, { useEffect, useState } from 'react';
import { AdminClient } from '../api/admin';

interface ServiceHealth {
  endpoint: string;
  status: 'healthy' | 'degraded' | 'unhealthy';
  latency_ms: number;
  version?: string;
  uptime_seconds?: number;
}

export const ServiceHealthPanel: React.FC = () => {
  const [services, setServices] = useState<ServiceHealth[]>([]);
  const adminClient = new AdminClient();

  useEffect(() => {
    const fetchHealth = async () => {
      const result = await adminClient.getServiceHealth();
      setServices(result.services);
    };

    fetchHealth();
    const interval = setInterval(fetchHealth, 5000); // Оновлення кожні 5 сек

    return () => clearInterval(interval);
  }, []);

  return (
    <div className="service-health-panel">
      <h2>Service Health</h2>
      <table>
        <thead>
          <tr>
            <th>Service</th>
            <th>Status</th>
            <th>Latency</th>
            <th>Version</th>
            <th>Uptime</th>
          </tr>
        </thead>
        <tbody>
          {services.map(service => (
            <tr key={service.endpoint}>
              <td>{service.endpoint}</td>
              <td className={`status-${service.status}`}>
                {service.status}
              </td>
              <td>{service.latency_ms.toFixed(2)}ms</td>
              <td>{service.version || 'N/A'}</td>
              <td>{service.uptime_seconds ? formatUptime(service.uptime_seconds) : 'N/A'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};
```

### Memory Statistics Panel

```typescript
// contextunity/dashboard/src/components/MemoryStatsPanel.tsx

import React, { useEffect, useState } from 'react';
import { AdminClient } from '../api/admin';

interface MemoryStats {
  semantic_memory: {
    total_nodes: number;
    total_edges: number;
  };
  episodic_memory: {
    total_episodes: number;
    recent_episodes_24h: number;
  };
  entity_memory: {
    total_facts: number;
  };
  procedural_memory: {
    total_tools: number;
  };
  working_memory: {
    active_sessions: number;
    redis_memory_mb: number;
  };
}

export const MemoryStatsPanel: React.FC<{ tenantId?: string }> = ({ tenantId }) => {
  const [stats, setStats] = useState<MemoryStats | null>(null);
  const adminClient = new AdminClient();

  useEffect(() => {
    const fetchStats = async () => {
      const result = await adminClient.getMemoryStats(tenantId);
      setStats(result);
    };

    fetchStats();
    const interval = setInterval(fetchStats, 10000); // Оновлення кожні 10 сек

    return () => clearInterval(interval);
  }, [tenantId]);

  if (!stats) return <div>Loading...</div>;

  return (
    <div className="memory-stats-panel">
      <h2>Memory Statistics</h2>
      
      <div className="memory-layer">
        <h3>1. Semantic Memory</h3>
        <p>Nodes: {stats.semantic_memory.total_nodes}</p>
        <p>Edges: {stats.semantic_memory.total_edges}</p>
      </div>

      <div className="memory-layer">
        <h3>2. Episodic Memory</h3>
        <p>Total Episodes: {stats.episodic_memory.total_episodes}</p>
        <p>Last 24h: {stats.episodic_memory.recent_episodes_24h}</p>
      </div>

      <div className="memory-layer">
        <h3>3. Entity Memory</h3>
        <p>Total Facts: {stats.entity_memory.total_facts}</p>
      </div>

      <div className="memory-layer">
        <h3>4. Procedural Memory</h3>
        <p>Total Tools: {stats.procedural_memory.total_tools}</p>
      </div>

      <div className="memory-layer">
        <h3>5. Working Memory</h3>
        <p>Active Sessions: {stats.working_memory.active_sessions}</p>
        <p>Redis Memory: {stats.working_memory.redis_memory_mb.toFixed(2)} MB</p>
      </div>
    </div>
  );
};
```

### Agent Management Panel

```typescript
// contextunity/dashboard/src/components/AgentManagementPanel.tsx

import React, { useEffect, useState } from 'react';
import { AdminClient } from '../api/admin';

interface Agent {
  agent_id: string;
  agent_name: string;
  service: string;
  role: string;
  permissions: string[];
  tenant_id?: string;
  allowed_tools: string[];
  denied_tools: string[];
}

export const AgentManagementPanel: React.FC = () => {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [selectedAgent, setSelectedAgent] = useState<Agent | null>(null);
  const adminClient = new AdminClient();

  useEffect(() => {
    const fetchAgents = async () => {
      const result = await adminClient.listAgents();
      setAgents(result.agents);
    };

    fetchAgents();
  }, []);

  const handleUpdatePermissions = async (agentId: string, permissions: string[]) => {
    await adminClient.updateAgentPermissions(agentId, permissions);
    // Refresh list
    const result = await adminClient.listAgents();
    setAgents(result.agents);
  };

  return (
    <div className="agent-management-panel">
      <h2>Agent Management</h2>
      
      <div className="agents-list">
        {agents.map(agent => (
          <div
            key={agent.agent_id}
            className={`agent-card ${selectedAgent?.agent_id === agent.agent_id ? 'selected' : ''}`}
            onClick={() => setSelectedAgent(agent)}
          >
            <h3>{agent.agent_name}</h3>
            <p>Service: {agent.service}</p>
            <p>Role: {agent.role}</p>
            <p>Permissions: {agent.permissions.length}</p>
          </div>
        ))}
      </div>

      {selectedAgent && (
        <div className="agent-details">
          <h3>Edit Agent: {selectedAgent.agent_name}</h3>
          <AgentPermissionsEditor
            agent={selectedAgent}
            onUpdate={handleUpdatePermissions}
          />
        </div>
      )}
    </div>
  );
};
```

### Trace Viewer

```typescript
// contextunity/dashboard/src/components/TraceViewer.tsx

import React, { useState } from 'react';
import { AdminClient } from '../api/admin';

interface TraceDetails {
  trace_id: string;
  units: Array<{
    unit_id: string;
    service: string;
    timestamp: string;
    operation: string;
  }>;
  chain_of_thought: Array<{
    agent: string;
    action: string;
    status: string;
    timestamp: string;
  }>;
  memory_access: Array<{
    layer: string;
    operation: string;
    timestamp: string;
  }>;
}

export const TraceViewer: React.FC = () => {
  const [traceId, setTraceId] = useState('');
  const [traceDetails, setTraceDetails] = useState<TraceDetails | null>(null);
  const adminClient = new AdminClient();

  const handleSearch = async () => {
    const result = await adminClient.getTraceDetails(traceId);
    setTraceDetails(result);
  };

  return (
    <div className="trace-viewer">
      <h2>Trace Viewer</h2>
      
      <div className="trace-search">
        <input
          type="text"
          value={traceId}
          onChange={(e) => setTraceId(e.target.value)}
          placeholder="Enter trace_id"
        />
        <button onClick={handleSearch}>Search</button>
      </div>

      {traceDetails && (
        <div className="trace-details">
          <h3>Trace: {traceDetails.trace_id}</h3>
          
          <div className="trace-timeline">
            {traceDetails.chain_of_thought.map((step, idx) => (
              <div key={idx} className="trace-step">
                <span className="agent">{step.agent}</span>
                <span className="action">{step.action}</span>
                <span className={`status status-${step.status}`}>
                  {step.status}
                </span>
                <span className="timestamp">{step.timestamp}</span>
              </div>
            ))}
          </div>

          <div className="memory-access-log">
            <h4>Memory Access</h4>
            {traceDetails.memory_access.map((access, idx) => (
              <div key={idx} className="memory-access">
                <span className="layer">{access.layer}</span>
                <span className="operation">{access.operation}</span>
                <span className="timestamp">{access.timestamp}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
```

## Інтеграція з існуючими сервісами

### Router інтегрує права агентів

```python
# contextrouter/src/contextrouter/core/agent_auth.py

from contextunity.governance.agent_registry import agent_registry
from contextcore import ContextToken, SecurityScopes

class AgentAuth:
    """Автентифікація та авторизація агентів."""
    
    @staticmethod
    def get_agent_token(agent_id: str) -> ContextToken:
        """Отримати ContextToken для агента."""
        config = agent_registry.get_agent_config(agent_id)
        if not config:
            raise ValueError(f"Agent {agent_id} not found")
        
        return config.to_context_token()
    
    @staticmethod
    def get_agent_security_scopes(agent_id: str) -> SecurityScopes:
        """Отримати SecurityScopes для агента."""
        config = agent_registry.get_agent_config(agent_id)
        if not config:
            raise ValueError(f"Agent {agent_id} not found")
        
        return config.to_security_scopes()
    
    @staticmethod
    def get_agent_tools(agent_id: str) -> tuple[list[str], list[str]]:
        """Отримати дозволені/заборонені тулзи для агента."""
        config = agent_registry.get_agent_config(agent_id)
        if not config:
            return ([], [])
        
        return (config.allowed_tools, config.denied_tools)

# Використання в Dispatcher Graph
async def agent_node(state: DispatcherState) -> dict[str, Any]:
    """LLM reasoning node з правами агента."""
    
    # Отримання agent_id з state
    agent_id = state.get("agent_id", "dispatcher")
    
    # Отримання прав агента
    token = AgentAuth.get_agent_token(agent_id)
    scopes = AgentAuth.get_agent_security_scopes(agent_id)
    allowed_tools, denied_tools = AgentAuth.get_agent_tools(agent_id)
    
    # Використання прав при виклику
    ...
```

### Brain інтегрує права для пам'яті

```python
# contextbrain/src/contextbrain/service/handlers/memory.py

from contextunity.governance.agent_registry import agent_registry
from contextcore import ContextToken

@grpc_error_handler
async def AddEpisode(self, request, context):
    """Persist episode з перевіркою прав."""
    unit = parse_unit(request)
    token = extract_token_from_context(context)
    
    # Перевірка прав через agent_registry
    agent_id = unit.payload.get("agent_id")
    if agent_id:
        agent_config = agent_registry.get_agent_config(agent_id)
        if not agent_config:
            raise PermissionError(f"Agent {agent_id} not found")
        
        # Перевірка права на запис пам'яті
        if not agent_config.has_permission("memory:write"):
            raise PermissionError(f"Agent {agent_id} lacks memory:write permission")
    
    # Запис episode
    await self.storage.add_episode(...)
```

## Координація пам'яті та трейсів між сервісами

### Trace Coordination через ContextUnit

```python
# contextunity/src/contextunity/tracing/trace_coordinator.py

from typing import Dict, List, Optional
from contextcore import ContextUnit
from contextunity.api.admin_client import AdminClient

class TraceCoordinator:
    """Координація trace через всі сервіси."""
    
    def __init__(self):
        self.admin_client = AdminClient()
    
    async def collect_trace(self, trace_id: str) -> Dict:
        """Зібрати повний trace через всі сервіси."""
        
        # 1. Запит до Brain для episodic memory
        brain_episodes = await self._get_brain_episodes(trace_id)
        
        # 2. Запит до Router для chain_of_thought
        router_cot = await self._get_router_cot(trace_id)
        
        # 3. Запит до Worker для workflow execution
        worker_executions = await self._get_worker_executions(trace_id)
        
        # 4. Запит до Commerce для операцій з товарами
        commerce_operations = await self._get_commerce_operations(trace_id)
        
        return {
            "trace_id": trace_id,
            "brain_episodes": brain_episodes,
            "router_chain_of_thought": router_cot,
            "worker_executions": worker_executions,
            "commerce_operations": commerce_operations,
            "memory_access": await self._get_memory_access(trace_id),
        }
    
    async def _get_brain_episodes(self, trace_id: str) -> List[Dict]:
        """Отримати episodes з Brain для trace."""
        # Запит до Brain через gRPC
        ...
    
    async def _get_router_cot(self, trace_id: str) -> List[Dict]:
        """Отримати chain_of_thought з Router."""
        # Запит до Router через gRPC
        ...
    
    async def _get_memory_access(self, trace_id: str) -> List[Dict]:
        """Отримати лог доступу до пам'яті."""
        # Запит до Brain для memory access log
        ...
```

### Memory Coordination через Brain

```python
# contextbrain/src/contextbrain/core/memory_coordinator.py

class MemoryCoordinator:
    """Координація пам'яті між рівнями."""
    
    async def compile_context(
        self,
        user_id: str,
        session_id: str,
        query: str,
        tenant_id: str,
    ) -> str:
        """Компілює context з усіх рівнів пам'яті."""
        
        # 1. Semantic Memory (Postgres)
        semantic_results = await self.storage.search(
            tenant_id=tenant_id,
            query=query,
            limit=5,
        )
        
        # 2. Episodic Memory (Postgres, time-decay)
        episodic_results = await self.storage.get_recent_episodes(
            user_id=user_id,
            session_id=session_id,
            limit=10,
            hours=24,
        )
        
        # 3. Entity Memory (Postgres)
        entity_facts = await self.storage.get_user_facts(
            user_id=user_id,
        )
        
        # 4. Procedural Memory (Tool Registry)
        relevant_tools = await self.storage.get_relevant_tools(
            query=query,
            limit=5,
        )
        
        # 5. Working Memory (Redis)
        working_state = await self.redis.get_session_state(
            session_id=session_id,
        )
        
        # Компіляція в context block
        context_block = self._assemble_context(
            semantic=semantic_results,
            episodic=episodic_results,
            entity=entity_facts,
            procedural=relevant_tools,
            working=working_state,
        )
        
        return context_block
```

## Підсумок

### 5-рівнева пам'ять

1. **Semantic Memory** (Postgres, pgvector) - стабільні знання
2. **Episodic Memory** (Postgres, pgvector) - недавні події (30 днів)
3. **Entity Memory** (Postgres) - постійні факти про користувача
4. **Procedural Memory** (Postgres, pgvector) - tool registry
5. **Working Memory** (Redis) - швидкий mutable state

**Координація:**
- Всі сервіси використовують Brain для узгодження пам'яті
- Trace coordination через ContextUnit.trace_id
- Memory coordination через MemoryCoordinator.compile_context()

### Налаштування прав агентів

- **AgentPermissionConfig** - конфігурація прав для кожного агента
- **AgentRegistry** - реєстр агентів та їх прав
- **Predefined roles** - ADMIN, OPERATOR, ANALYST, VIEWER, AGENT
- **Service permissions** - права для кожного сервісу (router:execute, brain:read, etc.)
- **Tool-level permissions** - allowed_tools / denied_tools для кожного агента

### Зони відповідальності

- **Router**: Оркестрація AI агентів, маршрутизація, Dispatcher Graph
- **Commerce**: Управління каталогом, обогащення (Gardener), матчинг (Matcher), генерація (Lexicon)
- **Worker**: Виконання workflows, середовища виконання (Docker/k3s/Pulumi)
- **Brain**: Управління 5-рівневою пам'яттю, RAG, Knowledge Graph, Taxonomy

### Адміністративний API

- **AdminService** - gRPC сервіс для адміністрації (port 50056)
- **ServiceHealthMonitor** - моніторинг стану сервісів
- **MemoryStatsCollector** - збір статистики пам'яті
- **TraceCoordinator** - координація trace через всі сервіси
- **MemoryCoordinator** - координація пам'яті між рівнями

### ContextUnity Dashboard

- **Service Health Panel** - стан всіх сервісів (real-time)
- **Memory Statistics** - статистика по рівнях пам'яті
- **Agent Management** - управління правами агентів
- **Trace Viewer** - перегляд trace через всі сервіси
- **Configuration Management** - конфігурація сервісів

**Доступ:** `unity.contextunity.com` (Cloudflare Tunnel + Access)

## Детальні зони відповідальності та конфігурації

### ContextRouter - Зона відповідальності

**Відповідальність:**
- Оркестрація AI агентів через Dispatcher Graph
- Маршрутизація запитів до тулзів
- Координація з Brain для RAG
- Управління сесіями та checkpointing

**Конфігурація:**
```toml
# contextrouter/config/agent_permissions.toml

[router.dispatcher]
agent_id = "dispatcher"
agent_name = "Dispatcher Agent"
role = "agent"
service = "router"
permissions = [
    "router:execute",
    "router:stream",
    "brain:read",
    "memory:read",
    "memory:write",
]
allowed_tools = ["*"]  # Всі тулзи
denied_tools = []
tenant_id = null  # Глобальний агент

[router.gardener]
agent_id = "gardener"
agent_name = "Gardener Agent"
role = "agent"
service = "router"
permissions = [
    "router:execute",
    "brain:read",
    "brain:write",
    "commerce:enrich",
    "memory:read",
    "memory:write",
]
allowed_tools = [
    "enrich_products",
    "query_memory",
    "upsert_knowledge",
    "create_kg_relation",
]
denied_tools = ["web_search", "file_write"]
tenant_id = null

[router.matcher]
agent_id = "matcher"
agent_name = "Matcher Agent"
role = "agent"
service = "router"
permissions = [
    "router:execute",
    "brain:read",
    "commerce:match",
    "memory:read",
]
allowed_tools = [
    "match_products",
    "query_memory",
]
denied_tools = []
tenant_id = null
```

**Memory Usage:**
- Working Memory (Redis): LangGraph checkpointing
- Episodic Memory (Brain): Зберігання conversation turns
- Semantic Memory (Brain): RAG retrieval
- Procedural Memory (Brain): Tool discovery

### ContextCommerce - Зона відповідальності

**Відповідальність:**
- Управління каталогом товарів (Django + Oscar)
- Обогащення товарів через Gardener
- Матчинг товарів через Matcher
- Генерація контенту через Lexicon
- Синхронізація з Horoshop

**Конфігурація:**
```toml
# contextcommerce/config/agent_permissions.toml

[commerce.gardener]
agent_id = "commerce_gardener"
agent_name = "Commerce Gardener"
role = "agent"
service = "commerce"
permissions = [
    "commerce:enrich",
    "brain:read",
    "brain:write",
    "memory:read",
    "memory:write",
]
allowed_tools = [
    "enrich_products",
    "query_memory",
    "upsert_knowledge",
    "get_taxonomy",
]
denied_tools = []
tenant_id = "traverse"  # Traverse-specific

[commerce.matcher]
agent_id = "commerce_matcher"
agent_name = "Commerce Matcher"
role = "agent"
service = "commerce"
permissions = [
    "commerce:match",
    "brain:read",
    "memory:read",
]
allowed_tools = [
    "match_products",
    "query_memory",
]
denied_tools = []
tenant_id = "traverse"

[commerce.lexicon]
agent_id = "commerce_lexicon"
agent_name = "Commerce Lexicon"
role = "agent"
service = "commerce"
permissions = [
    "commerce:generate",
    "brain:read",
    "memory:read",
]
allowed_tools = [
    "generate_content",
    "query_memory",
]
denied_tools = []
tenant_id = "traverse"
```

**Memory Usage:**
- Semantic Memory (Brain): Taxonomy, product classification
- Episodic Memory (Brain): Enrichment history
- Entity Memory (Brain): Product facts, brand information
- Knowledge Graph (Brain): Product relationships

### ContextWorker - Зона відповідальності

**Відповідальність:**
- Виконання Temporal workflows
- Виконання коду в Docker/k3s/Pulumi
- Управління середовищами виконання
- Запуск важких агентів

**Конфігурація:**
```toml
# contextworker/config/agent_permissions.toml

[worker.executor]
agent_id = "worker_executor"
agent_name = "Worker Executor"
role = "agent"
service = "worker"
permissions = [
    "worker:execute",
    "worker:deploy",
    "memory:read",
    "memory:write",
]
allowed_tools = [
    "execute_in_docker",
    "execute_in_k3s",
    "run_temporal_workflow",
    "deploy_via_pulumi",
]
denied_tools = []
tenant_id = null
```

**Memory Usage:**
- Episodic Memory (Brain): Workflow execution history
- Working Memory (Redis): Workflow state checkpointing

### ContextBrain - Зона відповідальності

**Відповідальність:**
- Управління 5-рівневою пам'яттю
- Semantic search та RAG
- Knowledge Graph management
- Taxonomy management
- Episodic memory coordination

**Конфігурація:**
```toml
# contextbrain/config/agent_permissions.toml

[brain.memory_manager]
agent_id = "brain_memory"
agent_name = "Brain Memory Manager"
role = "agent"
service = "brain"
permissions = [
    "brain:read",
    "brain:write",
    "brain:admin",
    "memory:read",
    "memory:write",
    "memory:admin",
]
allowed_tools = [
    "query_memory",
    "upsert_knowledge",
    "add_episode",
    "upsert_fact",
    "get_taxonomy",
    "create_kg_relation",
]
denied_tools = []
tenant_id = null
```

**Memory Usage:**
- Всі 5 рівнів пам'яті управляються Brain
- Координація пам'яті між сервісами
- Memory retention policies

### ContextShield - Зона відповідальності

**Відповідальність:**
- Фільтрація prompt injection
- Валідація запитів
- Аудит безпеки
- PII detection

**Конфігурація:**
```toml
# contextshield/config/agent_permissions.toml

[shield.filter]
agent_id = "shield_filter"
agent_name = "Shield Filter"
role = "agent"
service = "shield"
permissions = [
    "shield:filter",
    "shield:validate",
    "shield:audit",
]
allowed_tools = [
    "filter_prompt",
    "detect_pii",
    "audit_request",
]
denied_tools = []
tenant_id = null
```

### ContextZero - Зона відповідальності

**Відповідальність:**
- Redaction PII
- Anonymization
- Privacy proxy

**Конфігурація:**
```toml
# contextzero/config/agent_permissions.toml

[zero.redactor]
agent_id = "zero_redactor"
agent_name = "Zero Redactor"
role = "agent"
service = "zero"
permissions = [
    "zero:redact",
    "zero:anonymize",
]
allowed_tools = [
    "redact_pii",
    "anonymize",
]
denied_tools = []
tenant_id = null
```

## Конфігурація проектів

### Traverse

```toml
# projects/traverse/config/agents.toml

[traverse.gardener]
agent_id = "traverse_gardener"
agent_name = "Traverse Gardener"
role = "agent"
service = "commerce"
permissions = [
    "commerce:enrich",
    "brain:read",
    "brain:write",
]
allowed_tools = ["enrich_products", "query_memory"]
tenant_id = "traverse"

[traverse.matcher]
agent_id = "traverse_matcher"
agent_name = "Traverse Matcher"
role = "agent"
service = "commerce"
permissions = [
    "commerce:match",
    "brain:read",
]
allowed_tools = ["match_products", "query_memory"]
tenant_id = "traverse"
```

### NSZU Report Analyst

```toml
# projects/nszu_report_analyst/config/agents.toml

[nszu.analyst]
agent_id = "nszu_analyst"
agent_name = "NSZU Analyst"
role = "analyst"
service = "router"
permissions = [
    "router:execute",
    "brain:read",
    "memory:read",
]
allowed_tools = [
    "execute_sql",
    "query_memory",
    "get_cached_query",
]
denied_tools = ["web_search", "file_write"]
tenant_id = "nszu"
```

### PinkPony

```toml
# projects/pinkpony/config/agents.toml

[pinkpony.harvester]
agent_id = "pinkpony_harvester"
agent_name = "PinkPony Harvester"
role = "agent"
service = "router"
permissions = [
    "router:execute",
    "brain:read",
    "brain:write",
    "memory:read",
    "memory:write",
]
allowed_tools = [
    "harvest_news",
    "query_memory",
    "upsert_knowledge",
]
denied_tools = []
tenant_id = "pinkpony"
```

## Pulumi деплой ContextUnity Admin

```python
# contextworkshop/cicd/proxmox-k8s/modules/infrastructure.py

def deploy_contextunity_admin(
    k8s_provider,
    tailscale_config,
    environment: str,
    version: str,
):
    """Деплой ContextUnity Admin Service."""
    
    image_tag = "dev-latest" if environment == "dev" else version
    
    deployment = k8s.apps.v1.Deployment(
        f"contextunity-admin-{environment}",
        metadata={
            "namespace": f"contextunity-{environment}",
            "name": "contextunity-admin",
        },
        spec={
            "replicas": 2 if environment == "prod" else 1,
            "template": {
                "spec": {
                    "containers": [{
                        "name": "admin",
                        "image": f"contextunity/admin:{image_tag}",
                        "env": [
                            {"name": "ENVIRONMENT", "value": environment},
                            {"name": "ADMIN_GRPC_PORT", "value": "50056"},
                            {"name": "ADMIN_HTTP_PORT", "value": "8080"},
                            {"name": "TAILSCALE_HOSTNAME", 
                             "value": f"unity-{environment}.contextunity.ts.net"},
                            # Endpoints для моніторингу
                            {"name": "ROUTER_ENDPOINT", 
                             "value": f"router-{environment}.contextunity.ts.net:50051"},
                            {"name": "BRAIN_ENDPOINT", 
                             "value": f"brain-{environment}.contextunity.ts.net:50051"},
                            {"name": "WORKER_ENDPOINT", 
                             "value": f"worker-{environment}.contextunity.ts.net:50054"},
                            {"name": "COMMERCE_ENDPOINT", 
                             "value": f"commerce-{environment}.contextunity.ts.net:50055"},
                            {"name": "SHIELD_ENDPOINT", 
                             "value": f"shield-{environment}.contextunity.ts.net:50052"},
                            {"name": "ZERO_ENDPOINT", 
                             "value": f"zero-{environment}.contextunity.ts.net:50053"},
                        ],
                    }],
                },
            },
        },
        opts=pulumi.ResourceOptions(provider=k8s_provider),
    )
    
    # Service для gRPC
    service_grpc = k8s.core.v1.Service(
        f"contextunity-admin-grpc-{environment}",
        metadata={
            "namespace": f"contextunity-{environment}",
            "name": "contextunity-admin-grpc",
        },
        spec={
            "selector": {"app": "contextunity-admin"},
            "ports": [{"port": 50056, "targetPort": 50056, "name": "grpc"}],
            "type": "ClusterIP",
        },
        opts=pulumi.ResourceOptions(provider=k8s_provider),
    )
    
    # Service для HTTP (Dashboard)
    service_http = k8s.core.v1.Service(
        f"contextunity-admin-http-{environment}",
        metadata={
            "namespace": f"contextunity-{environment}",
            "name": "contextunity-admin-http",
        },
        spec={
            "selector": {"app": "contextunity-admin"},
            "ports": [{"port": 8080, "targetPort": 8080, "name": "http"}],
            "type": "ClusterIP",
        },
        opts=pulumi.ResourceOptions(provider=k8s_provider),
    )
    
    return {
        "deployment": deployment,
        "service_grpc": service_grpc,
        "service_http": service_http,
    }
```

## Cloudflare Tunnel для Dashboard

```yaml
# contextunity/dashboard/cloudflare-tunnel.yml

tunnel: ${TUNNEL_ID}
credentials-file: /etc/cloudflared/credentials.json

ingress:
  # Dashboard (HTTP)
  - hostname: unity.contextunity.com
    service: http://localhost:8080
  
  # Admin API (gRPC через HTTP/2)
  - hostname: unity-api.contextunity.com
    service: http://localhost:50056
    originRequest:
      httpHostHeader: unity-api.contextunity.com
      noHappyEyeballs: true
```

## Підсумок архітектури управління

### 5-рівнева пам'ять (координується через Brain)

1. **Semantic Memory** (Postgres, pgvector) - стабільні знання
2. **Episodic Memory** (Postgres, pgvector) - недавні події (30 днів retention)
3. **Entity Memory** (Postgres) - постійні факти про користувача
4. **Procedural Memory** (Postgres, pgvector) - tool registry
5. **Working Memory** (Redis) - швидкий mutable state

**Координація:**
- Всі сервіси використовують Brain для узгодження пам'яті
- Trace coordination через ContextUnit.trace_id
- Memory coordination через MemoryCoordinator.compile_context()

### Налаштування прав агентів

- **AgentPermissionConfig** - конфігурація прав для кожного агента
- **AgentRegistry** - централізований реєстр агентів та їх прав
- **Predefined roles** - ADMIN, OPERATOR, ANALYST, VIEWER, AGENT
- **Service permissions** - права для кожного сервісу
- **Tool-level permissions** - allowed_tools / denied_tools для кожного агента
- **Tenant isolation** - кожен агент може мати tenant_id

### Зони відповідальності

- **Router**: Оркестрація AI агентів, маршрутизація, Dispatcher Graph
- **Commerce**: Управління каталогом, обогащення, матчинг, генерація
- **Worker**: Виконання workflows, середовища виконання
- **Brain**: Управління 5-рівневою пам'яттю, RAG, Knowledge Graph
- **Shield**: Фільтрація, валідація, аудит
- **Zero**: Redaction, anonymization

### Адміністративний API

- **AdminService** - gRPC сервіс для адміністрації (port 50056)
- **ServiceHealthMonitor** - моніторинг стану всіх сервісів
- **MemoryStatsCollector** - збір статистики пам'яті з Brain
- **TraceCoordinator** - координація trace через всі сервіси
- **MemoryCoordinator** - координація пам'яті між рівнями

### ContextUnity Dashboard

- **Service Health Panel** - стан всіх сервісів (real-time оновлення)
- **Memory Statistics** - статистика по рівнях пам'яті
- **Agent Management** - управління правами агентів
- **Trace Viewer** - перегляд trace через всі сервіси
- **Configuration Management** - конфігурація сервісів

**Доступ:** `unity.contextunity.com` (Cloudflare Tunnel + Access)

## MCP Server для Admin Dashboard

### ContextUnity Admin MCP Server

**Доступ через MCP:**
- **stdio**: для Cursor/Antigravity/Claude Desktop
- **SSE**: для web клієнтів (port 8101)

**20+ tools в 6 категоріях:**
- **health**: стан сервісів, метрики, connectivity
- **memory**: статистика 5-рівневої пам'яті
- **agents**: управління агентами та правами
- **traces**: перегляд trace через всі сервіси
- **analytics**: системна аналітика, помилки, продуктивність
- **healing**: виявлення помилок та автоматичне healing

**Детальна реалізація:** Див. `plans/net/mcp-self-healing-analytics.md`
