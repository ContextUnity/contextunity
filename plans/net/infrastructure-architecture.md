# ContextUnity Infrastructure Architecture

Детальний аналіз інфраструктури, модульної архітектури роутера та деплою сервісів.

## Архітектура інфраструктури

### Загальна структура

```
┌─────────────────────────────────────────────────────────────┐
│              k8s Cluster (Proxmox VMs)                     │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐  │
│  │         Infrastructure Services (Tailscale)          │  │
│  │         (Внутрішні, завжди онлайн)                  │  │
│  ├─────────────────────────────────────────────────────┤  │
│  │                                                      │  │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────┐ │  │
│  │  │ ContextRouter│  │ ContextBrain │  │ Context  │ │  │
│  │  │              │  │              │  │ Worker   │ │  │
│  │  │ router.ts.net│  │ brain.ts.net │  │ worker.  │ │  │
│  │  │ :50051       │  │ :50051       │  │ ts.net    │ │  │
│  │  │              │  │              │  │ :7233    │ │  │
│  │  │ Dispatcher   │  │ Knowledge    │  │ Temporal │ │  │
│  │  │ Graph        │  │ Store        │  │ Runtime  │ │  │
│  │  │ (завжди      │  │              │  │          │ │  │
│  │  │  активний)   │  │              │  │          │ │  │
│  │  └──────┬───────┘  └──────┬───────┘  └────┬─────┘ │  │
│  │         │                  │               │       │  │
│  │         └──────────────────┴───────────────┘       │  │
│  │                  Tailscale Mesh                     │  │
│  └─────────────────────────────────────────────────────┘  │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐  │
│  │      Security Services (Tailscale)                  │  │
│  │      (Публікують тулзи для роутера)                │  │
│  ├─────────────────────────────────────────────────────┤  │
│  │                                                      │  │
│  │  ┌──────────────┐  ┌──────────────┐               │  │
│  │  │ ContextShield│  │ ContextZero   │               │  │
│  │  │              │  │               │               │  │
│  │  │ shield.ts.net│  │ zero.ts.net   │               │  │
│  │  │ :50052       │  │ :50053        │               │  │
│  │  │              │  │               │               │  │
│  │  │ Публікує:    │  │ Публікує:     │               │  │
│  │  │ - filter     │  │ - redact      │               │  │
│  │  │ - validate   │  │ - anonymize   │               │  │
│  │  │ - audit      │  │ - proxy       │               │  │
│  │  └──────┬───────┘  └──────┬───────┘               │  │
│  │         │                  │                        │  │
│  │         └──────────┬───────┘                        │  │
│  │                    │                                 │  │
│  │         ┌──────────▼──────────┐                     │  │
│  │         │  Auto-registration  │                     │  │
│  │         │  to Router          │                     │  │
│  │         └─────────────────────┘                     │  │
│  └─────────────────────────────────────────────────────┘  │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐  │
│  │      Projects (Cloudflare Tunnel)                  │  │
│  │      (Публічні, підключаються до інфраструктури)   │  │
│  ├─────────────────────────────────────────────────────┤  │
│  │                                                      │  │
│  │  ┌──────────────┐              ┌──────────────┐    │  │
│  │  │   Project    │              │   Project    │    │  │
│  │  │   (nszu)     │              │  (traverse)  │    │  │
│  │  │              │              │              │    │  │
│  │  │ nszu.        │              │ traverse.    │    │  │
│  │  │ contextunity │              │ contextunity │    │  │
│  │  │ .com         │              │ .com         │    │  │
│  │  │              │              │              │    │  │
│  │  │ Підключення: │              │ Підключення: │    │  │
│  │  │ - Router     │              │ - Router     │    │  │
│  │  │   (Tailscale)│              │   (Tailscale)│    │  │
│  │  │ - Brain      │              │ - Brain      │    │  │
│  │  │   (Tailscale)│              │   (Tailscale)│    │  │
│  │  └──────────────┘              └──────────────┘    │  │
│  │                                                      │  │
│  └─────────────────────────────────────────────────────┘  │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

## Модульна архітектура роутера

### Система реєстрації компонентів

Router використовує **динамічну систему реєстрації** з автоматичним discovery:

#### 1. Реєстрація при імпорті (Import-time registration)

```python
# contextrouter/core/registry.py

# Графи реєструються через декоратор
@register_graph("dispatcher")
def build_dispatcher_graph():
    return StateGraph(...)

# Агенти реєструються через декоратор
@register_agent("extract_query")
class ExtractQueryAgent:
    ...

# Конектори реєструються через декоратор
@register_connector("web")
class WebConnector:
    ...

# Провайдери реєструються через декоратор
@register_provider("brain")
class BrainProvider:
    ...
```

#### 2. Автоматичний discovery тулзів

```python
# contextrouter/modules/tools/__init__.py

def discover_all_tools() -> list[BaseTool]:
    """Автоматично знаходить всі тулзи з різних джерел."""
    tools = []
    
    # 1. Зареєстровані тулзи
    tools.extend(_tool_registry.values())
    
    # 2. Тулзи з connector modules
    from contextrouter.modules.connectors import api, file, rss, web
    # Автоматично знаходить BaseTool класи
    
    # 3. Тулзи з commerce modules
    from contextrouter.cortex.graphs.commerce import tools
    
    # 4. Тулзи з news_engine
    from contextrouter.cortex.graphs.news_engine.agents import language_tool
    
    # 5. Redis memory tools
    from contextrouter.modules.tools.redis_memory import ...
    
    return tools
```

#### 3. Dispatcher Graph - завжди активний

```python
# contextrouter/cortex/graphs/dispatcher_agent/builder.py

def build_dispatcher_graph() -> StateGraph:
    """Будує граф з автоматичним discovery тулзів."""
    
    # Автоматично знаходить всі тулзи
    tools = discover_all_tools()
    
    # Створює граф з усіма тулзами
    workflow = StateGraph(DispatcherState)
    workflow.add_node("agent", agent_node)
    workflow.add_node("security", security_guard_node)
    workflow.add_node("tools", ToolNode(tools))
    
    return workflow
```

**Dispatcher Graph запускається при старті Router:**
- Singleton `DispatcherService` ініціалізується один раз
- Граф компілюється з усіма доступними тулзами
- Завжди готовий обробляти запити

## Як сервіси публікують тулзи

### ContextShield публікує тулзи

```python
# contextshield/src/contextshield/tools.py

from langchain_core.tools import tool
from contextrouter.modules.tools import register_tool

@tool
def filter_prompt(text: str) -> str:
    """Filter prompt for injection attacks."""
    # ContextShield logic
    return filtered_text

@tool
def detect_pii(text: str) -> dict:
    """Detect PII in text."""
    # ContextShield logic
    return {"pii_found": True, "entities": [...]}

@tool
def audit_request(request: dict) -> dict:
    """Audit request for security."""
    # ContextShield logic
    return audit_result

# Реєстрація при імпорті модуля
register_tool(filter_prompt)
register_tool(detect_pii)
register_tool(audit_request)
```

### ContextZero публікує тулзи

```python
# contextzero/src/contextzero/tools.py

from langchain_core.tools import tool
from contextrouter.modules.tools import register_tool

@tool
def redact_pii(text: str) -> str:
    """Redact PII from text."""
    # ContextZero logic
    return redacted_text

@tool
def anonymize(text: str) -> str:
    """Anonymize text."""
    # ContextZero logic
    return anonymized_text

# Реєстрація при імпорті модуля
register_tool(redact_pii)
register_tool(anonymize)
```

### Як Router знаходить тулзи від сервісів

**Варіант 1: gRPC Service Discovery**

```python
# contextrouter/modules/tools/service_discovery.py

async def discover_service_tools(service_endpoint: str) -> list[BaseTool]:
    """Discover tools from remote service via gRPC."""
    
    # Підключення до сервісу через Tailscale
    async with grpc.aio.insecure_channel(service_endpoint) as channel:
        stub = ToolDiscoveryServiceStub(channel)
        
        # Запит списку тулзів
        request = ListToolsRequest()
        response = await stub.ListTools(request)
        
        # Створення wrapper тулзів
        tools = []
        for tool_info in response.tools:
            wrapper = RemoteToolWrapper(
                service_endpoint=service_endpoint,
                tool_name=tool_info.name,
                description=tool_info.description,
                input_schema=tool_info.input_schema,
            )
            tools.append(wrapper)
        
        return tools
```

**Варіант 2: Plugin Scanning**

```python
# contextrouter/core/registry.py

def scan(plugin_dir: Path) -> None:
    """Сканує директорію для Python плагінів."""
    
    for plugin_file in plugin_dir.glob("*.py"):
        # Імпортує модуль - автоматично реєструє тулзи
        importlib.import_module(plugin_file.stem)
```

**Варіант 3: gRPC Tool Registration Service**

```python
# contextrouter/service/tool_registry_service.py

class ToolRegistryService(router_pb2_grpc.ToolRegistryServiceServicer):
    """Сервіс для реєстрації тулзів від інших сервісів."""
    
    async def RegisterTools(self, request, context):
        """Реєстрація тулзів від сервісу."""
        
        for tool_info in request.tools:
            wrapper = RemoteToolWrapper(
                service_endpoint=request.service_endpoint,
                tool_name=tool_info.name,
                description=tool_info.description,
            )
            register_tool(wrapper)
        
        return RegisterToolsResponse(success=True)
```

## Як працює підключення проектів

### Проект підключається до Router

```python
# projects/nszu/src/nszu/config.py

from contextrouter import RouterClient
from contextcore import BrainClient

class NSZUConfig:
    """Конфігурація проекту."""
    
    # Підключення до інфраструктури через Tailscale
    router_client = RouterClient(
        endpoint="router.contextunity.ts.net:50051",  # Tailscale
        mode="grpc",
    )
    
    brain_client = BrainClient(
        endpoint="brain.contextunity.ts.net:50051",  # Tailscale
        mode="grpc",
    )
    
    # Використання Router для обробки запитів
    async def process_request(self, user_message: str):
        """Обробка запиту через Router."""
        
        # Виклик Dispatcher Graph через Router
        result = await self.router_client.invoke_dispatcher(
            messages=[{"role": "user", "content": user_message}],
            session_id="nszu_session",
            platform="nszu",
        )
        
        return result
```

### Router обробляє запити через Dispatcher Graph

```python
# contextrouter/cortex/services/dispatcher.py

class DispatcherService:
    """Singleton сервіс з завжди активним графом."""
    
    async def invoke(self, messages, session_id, platform, ...):
        """Обробка запиту через Dispatcher Graph."""
        
        # Dispatcher Graph завжди активний
        state = {
            "messages": messages,
            "session_id": session_id,
            "platform": platform,
            ...
        }
        
        # Виконання через граф
        result = await self._graph.ainvoke(state, config=config)
        
        return result
```

### Dispatcher Graph використовує всі доступні тулзи

```python
# contextrouter/cortex/graphs/dispatcher_agent/builder.py

async def agent_node(state: DispatcherState):
    """Agent node - вирішує які тулзи використати."""
    
    # Автоматично знаходить всі тулзи (включаючи від сервісів)
    tools = discover_all_tools()
    
    # LLM вирішує які тулзи використати
    llm_with_tools = llm.bind_tools(tools)
    response = await llm_with_tools.ainvoke(state["messages"])
    
    return {"messages": [response]}
```

## Worker як Tool Router для важких агентів

### Worker публікує середовища виконання

```python
# contextworker/src/contextworker/environments.py

from langchain_core.tools import tool
from contextrouter.modules.tools import register_tool

@tool
def execute_code(code: str, language: str = "python") -> dict:
    """Execute code in isolated environment.
    
    Args:
        code: Code to execute
        language: Programming language (python, javascript, etc.)
    
    Returns:
        Execution result with stdout, stderr, exit_code
    """
    # Worker виконує код в ізольованому середовищі
    # (Docker, k3s, Pulumi)
    return {
        "stdout": "...",
        "stderr": "",
        "exit_code": 0,
    }

@tool
def run_workflow(workflow_type: str, payload: dict) -> dict:
    """Run Temporal workflow.
    
    Args:
        workflow_type: Type of workflow
        payload: Workflow payload
    
    Returns:
        Workflow result
    """
    # Worker запускає Temporal workflow
    return workflow_result

# Реєстрація тулзів
register_tool(execute_code)
register_tool(run_workflow)
```

### Worker як Tool Router

```python
# contextworker/src/contextworker/tool_router.py

class WorkerToolRouter:
    """Router для важких агентів та виконання коду."""
    
    async def route_tool_call(self, tool_name: str, **kwargs):
        """Маршрутизує виклик тулза до відповідного середовища."""
        
        if tool_name == "execute_code":
            # Виконання в Docker
            return await self._execute_in_docker(**kwargs)
        
        elif tool_name == "run_workflow":
            # Запуск Temporal workflow
            return await self._run_temporal_workflow(**kwargs)
        
        elif tool_name.startswith("pulumi_"):
            # Виконання через Pulumi
            return await self._execute_via_pulumi(**kwargs)
        
        elif tool_name.startswith("k3s_"):
            # Виконання в k3s
            return await self._execute_in_k3s(**kwargs)
```

## Версіонування та середовища (dev/stage/prod)

### k8s Namespaces для середовищ

```yaml
# k8s/namespaces.yaml

apiVersion: v1
kind: Namespace
metadata:
  name: contextunity-dev
  labels:
    environment: dev
---
apiVersion: v1
kind: Namespace
metadata:
  name: contextunity-stage
  labels:
    environment: stage
---
apiVersion: v1
kind: Namespace
metadata:
  name: contextunity-prod
  labels:
    environment: prod
```

### Версіонування сервісів

```yaml
# k8s/deployments/router-dev.yaml

apiVersion: apps/v1
kind: Deployment
metadata:
  name: contextrouter
  namespace: contextunity-dev
spec:
  replicas: 1
  template:
    spec:
      containers:
      - name: router
        image: contextunity/router:dev-latest
        env:
        - name: ENVIRONMENT
          value: "dev"
        - name: ROUTER_VERSION
          value: "dev"
```

```yaml
# k8s/deployments/router-prod.yaml

apiVersion: apps/v1
kind: Deployment
metadata:
  name: contextrouter
  namespace: contextunity-prod
spec:
  replicas: 3
  template:
    spec:
      containers:
      - name: router
        image: contextunity/router:v1.2.3
        env:
        - name: ENVIRONMENT
          value: "prod"
        - name: ROUTER_VERSION
          value: "v1.2.3"
```

### Tailscale для різних середовищ

```python
# Tailscale hostnames для різних середовищ

# Dev
router-dev.contextunity.ts.net
brain-dev.contextunity.ts.net

# Stage
router-stage.contextunity.ts.net
brain-stage.contextunity.ts.net

# Prod
router.contextunity.ts.net
brain.contextunity.ts.net
```

### Конфігурація проекту для середовищ

```python
# projects/nszu/config.py

import os

ENVIRONMENT = os.getenv("ENVIRONMENT", "dev")

if ENVIRONMENT == "dev":
    ROUTER_ENDPOINT = "router-dev.contextunity.ts.net:50051"
    BRAIN_ENDPOINT = "brain-dev.contextunity.ts.net:50051"
elif ENVIRONMENT == "stage":
    ROUTER_ENDPOINT = "router-stage.contextunity.ts.net:50051"
    BRAIN_ENDPOINT = "brain-stage.contextunity.ts.net:50051"
else:  # prod
    ROUTER_ENDPOINT = "router.contextunity.ts.net:50051"
    BRAIN_ENDPOINT = "brain.contextunity.ts.net:50051"
```

## Централізований деплой через Pulumi

### Структура Pulumi для інфраструктури

```
contextworkshop/cicd/
├── proxmox-k8s/          # Proxmox k8s деплой
│   ├── __main__.py
│   ├── modules/
│   │   ├── k8s_cluster.py    # Створення k3s кластера
│   │   ├── infrastructure.py # Router, Brain, Worker
│   │   ├── security.py        # Shield, Zero
│   │   ├── projects.py       # Проекти
│   │   └── tailscale.py      # Tailscale setup
│   └── config.py
└── projects/              # Деплой проектів
    ├── nszu/
    └── traverse/
```

### Pulumi програма для інфраструктури

```python
# contextworkshop/cicd/proxmox-k8s/__main__.py

import pulumi
from .modules import k8s_cluster, infrastructure, security, tailscale

def main():
    config = pulumi.Config()
    environment = config.get("environment", "dev")
    
    # 1. Створити k3s кластер
    cluster = k8s_cluster.create_k3s_cluster(
        master_vm="k8s-master",
        worker_vms=["k8s-worker-1", "k8s-worker-2"],
        namespace=f"contextunity-{environment}",
    )
    
    # 2. Налаштувати Tailscale
    tailscale_config = tailscale.setup_tailscale(
        tailnet="contextunity.ts.net",
        nodes=cluster.nodes,
        environment=environment,
    )
    
    # 3. Деплой інфраструктури (Router, Brain, Worker)
    infra = infrastructure.deploy_infrastructure(
        k8s_provider=cluster.provider,
        tailscale_config=tailscale_config,
        environment=environment,
        version=config.get(f"{environment}_version"),
    )
    
    # 4. Деплой security сервісів (Shield, Zero)
    security_services = security.deploy_security_services(
        k8s_provider=cluster.provider,
        tailscale_config=tailscale_config,
        environment=environment,
        router_endpoint=infra.router_endpoint,
    )
    
    # Export endpoints
    pulumi.export("router_endpoint", infra.router_endpoint)
    pulumi.export("brain_endpoint", infra.brain_endpoint)
    pulumi.export("worker_endpoint", infra.worker_endpoint)
```

### Версіонування через Pulumi

```python
# contextworkshop/cicd/proxmox-k8s/modules/infrastructure.py

def deploy_contextrouter(
    k8s_provider,
    tailscale_config,
    environment: str,
    version: str,
):
    """Деплой ContextRouter з версіонуванням."""
    
    # Image tag залежить від середовища та версії
    if environment == "dev":
        image_tag = "dev-latest"
    elif environment == "stage":
        image_tag = f"stage-{version}"
    else:  # prod
        image_tag = version  # v1.2.3
    
    deployment = k8s.apps.v1.Deployment(
        f"contextrouter-{environment}",
        metadata={
            "namespace": f"contextunity-{environment}",
            "name": "contextrouter",
        },
        spec={
            "replicas": 3 if environment == "prod" else 1,
            "template": {
                "spec": {
                    "containers": [{
                        "name": "router",
                        "image": f"contextunity/router:{image_tag}",
                        "env": [
                            {"name": "ENVIRONMENT", "value": environment},
                            {"name": "ROUTER_VERSION", "value": version},
                            {"name": "TAILSCALE_HOSTNAME", 
                             "value": f"router-{environment}.contextunity.ts.net"},
                        ],
                    }],
                },
            },
        },
        opts=pulumi.ResourceOptions(provider=k8s_provider),
    )
    
    return deployment
```

## Детальний аналіз модульної архітектури роутера

### Компоненти системи реєстрації

#### 1. Graph Registry

```python
# contextrouter/core/registry.py

graph_registry = Registry(name="graphs", builtin_map={})

@register_graph("dispatcher")
def build_dispatcher_graph():
    """Dispatcher graph - завжди активний."""
    return build_dispatcher_graph()

@register_graph("rag_retrieval")
def build_rag_graph():
    """RAG graph для retrieval."""
    return build_rag_graph()

@register_graph("commerce")
def build_commerce_graph():
    """Commerce graph для обробки товарів."""
    return build_commerce_graph()
```

**Використання:**
```python
# Router може використовувати різні графи
graph = graph_registry.get("dispatcher")  # Завжди активний
# Або
graph = graph_registry.get("rag_retrieval")  # Спеціалізований
```

#### 2. Agent Registry

```python
agent_registry = Registry(name="agents", builtin_map={
    "extract_query": "contextrouter.cortex.graphs.rag_retrieval.agents.ExtractQueryAgent",
    "detect_intent": "contextrouter.cortex.graphs.rag_retrieval.agents.DetectIntentAgent",
    "retrieve": "contextrouter.cortex.graphs.rag_retrieval.agents.RetrieveAgent",
    "generate": "contextrouter.cortex.graphs.rag_retrieval.agents.GenerateAgent",
})

@register_agent("custom_agent")
class CustomAgent:
    """Custom agent для специфічних задач."""
    ...
```

#### 3. Tool Registry

```python
# contextrouter/modules/tools/__init__.py

_tool_registry: dict[str, BaseTool] = {}

def register_tool(tool_instance: BaseTool):
    """Реєстрація тулза."""
    _tool_registry[tool_instance.name] = tool_instance

def discover_all_tools() -> list[BaseTool]:
    """Автоматичний discovery всіх тулзів."""
    tools = []
    
    # 1. Зареєстровані тулзи
    tools.extend(_tool_registry.values())
    
    # 2. Тулзи з модулів (автоматичний scan)
    # 3. Тулзи від сервісів (gRPC discovery)
    # 4. Тулзи з плагінів (plugin scanning)
    
    return tools
```

#### 4. Provider Registry

```python
_provider_registry: dict[str, Any] = {}

@register_provider("brain")
class BrainProvider:
    """Provider для Brain сервісу."""
    ...

@register_provider("redis")
class RedisProvider:
    """Provider для Redis."""
    ...
```

#### 5. Connector Registry

```python
_connector_registry: dict[str, Any] = {}

@register_connector("web")
class WebConnector:
    """Connector для web пошуку."""
    ...

@register_connector("api")
class APIConnector:
    """Connector для API викликів."""
    ...
```

#### 6. Model Registry

```python
# contextrouter/modules/models/registry.py

class ModelRegistry:
    """Реєстр LLM моделей та провайдерів."""
    
    def register_provider(self, provider: str, config: dict):
        """Реєстрація LLM провайдера."""
        ...
    
    def register_model(self, provider: str, model_name: str, config: dict):
        """Реєстрація конкретної моделі."""
        ...
```

### Як працює автореєстрація

#### При старті Router

```python
# contextrouter/service/server.py

async def serve():
    """Запуск Router сервісу."""
    
    # 1. Сканування плагінів
    plugin_dir = Path("plugins")
    scan(plugin_dir)
    
    # 2. Discovery тулзів від сервісів
    await discover_service_tools()
    
    # 3. Ініціалізація Dispatcher Graph
    dispatcher_service = DispatcherService()
    # Граф автоматично знаходить всі тулзи через discover_all_tools()
    
    # 4. Запуск gRPC сервера
    server = grpc.aio.server()
    router_pb2_grpc.add_RouterServiceServicer_to_server(
        DispatcherService(), server
    )
    await server.start()
```

#### Discovery тулзів від сервісів

```python
# contextrouter/modules/tools/service_discovery.py

async def discover_service_tools():
    """Автоматичний discovery тулзів від сервісів."""
    
    # Список сервісів з конфігурації
    services = [
        "shield.contextunity.ts.net:50052",
        "zero.contextunity.ts.net:50053",
        "worker.contextunity.ts.net:50054",
    ]
    
    for service_endpoint in services:
        try:
            # Запит тулзів через gRPC
            tools = await discover_service_tools(service_endpoint)
            
            # Реєстрація тулзів
            for tool in tools:
                register_tool(tool)
                
        except Exception as e:
            logger.warning(f"Failed to discover tools from {service_endpoint}: {e}")
```

## Як працює підключення проектів

### Проект → Router → Brain

```
1. Проект (nszu) отримує запит від користувача
   ↓
2. Проект викликає Router через gRPC (Tailscale)
   router.contextunity.ts.net:50051
   ↓
3. Router обробляє через Dispatcher Graph
   - Agent node вирішує які тулзи використати
   - Security guard перевіряє дозволи
   - Tool node виконує тулзи
   ↓
4. Якщо потрібен Brain:
   - Router викликає Brain через gRPC (Tailscale)
   brain.contextunity.ts.net:50051
   ↓
5. Brain повертає результат
   ↓
6. Router повертає результат проекту
   ↓
7. Проект повертає результат користувачу
```

### Приклад коду проекту

```python
# projects/nszu/src/nszu/views.py

from contextrouter import RouterClient
from contextcore import BrainClient

router_client = RouterClient(
    endpoint="router.contextunity.ts.net:50051",
    mode="grpc",
)

async def handle_user_request(request):
    """Обробка запиту користувача."""
    
    # Виклик Router через gRPC
    result = await router_client.invoke_dispatcher(
        messages=[{"role": "user", "content": request.message}],
        session_id=request.session_id,
        platform="nszu",
        # Router автоматично використає всі доступні тулзи
        # включаючи Brain для retrieval
    )
    
    return result["messages"][-1].content
```

## Worker як Tool Router

### Worker публікує середовища виконання

```python
# contextworker/src/contextworker/tools.py

from langchain_core.tools import tool
from contextrouter.modules.tools import register_tool

@tool
def execute_in_docker(code: str, image: str = "python:3.11") -> dict:
    """Execute code in Docker container.
    
    Args:
        code: Code to execute
        image: Docker image to use
    
    Returns:
        Execution result
    """
    # Worker виконує код в Docker
    return await worker.execute_in_docker(code, image)

@tool
def execute_in_k3s(code: str, namespace: str = "default") -> dict:
    """Execute code in k3s pod.
    
    Args:
        code: Code to execute
        namespace: k3s namespace
    
    Returns:
        Execution result
    """
    # Worker виконує код в k3s
    return await worker.execute_in_k3s(code, namespace)

@tool
def run_temporal_workflow(workflow_type: str, payload: dict) -> dict:
    """Run Temporal workflow.
    
    Args:
        workflow_type: Type of workflow
        payload: Workflow payload
    
    Returns:
        Workflow result
    """
    # Worker запускає Temporal workflow
    return await worker.run_workflow(workflow_type, payload)

# Реєстрація тулзів
register_tool(execute_in_docker)
register_tool(execute_in_k3s)
register_tool(run_temporal_workflow)
```

### Worker Tool Router

```python
# contextworker/src/contextworker/tool_router.py

class WorkerToolRouter:
    """Router для важких агентів та виконання коду."""
    
    def __init__(self):
        self.docker_executor = DockerExecutor()
        self.k3s_executor = K3sExecutor()
        self.temporal_client = TemporalClient()
        self.pulumi_executor = PulumiExecutor()
    
    async def route_tool_call(self, tool_name: str, **kwargs):
        """Маршрутизує виклик тулза до відповідного середовища."""
        
        if tool_name == "execute_in_docker":
            return await self.docker_executor.execute(**kwargs)
        
        elif tool_name == "execute_in_k3s":
            return await self.k3s_executor.execute(**kwargs)
        
        elif tool_name == "run_temporal_workflow":
            return await self.temporal_client.start_workflow(**kwargs)
        
        elif tool_name.startswith("pulumi_"):
            return await self.pulumi_executor.execute(**kwargs)
        
        else:
            raise ValueError(f"Unknown tool: {tool_name}")
```

## k8s деплой на Proxmox

### Структура кластера

```
Proxmox Host
├── VM: k8s-master (2 CPU, 4GB RAM)
│   └── k3s control plane
│       └── Namespaces:
│           ├── contextunity-dev
│           ├── contextunity-stage
│           └── contextunity-prod
│
├── VM: k8s-worker-1 (4 CPU, 8GB RAM)
│   └── Infrastructure pods (Router, Brain, Worker)
│
├── VM: k8s-worker-2 (4 CPU, 8GB RAM)
│   └── Security pods (Shield, Zero)
│
└── VM: k8s-worker-3 (2 CPU, 4GB RAM)
    └── Project pods (nszu, traverse)
```

### k3s Setup

```bash
# Master node
curl -sfL https://get.k3s.io | sh -
# Отримати token: /var/lib/rancher/k3s/server/node-token

# Worker nodes
curl -sfL https://get.k3s.io | \
  K3S_URL=https://k8s-master:6443 \
  K3S_TOKEN=<token> \
  sh -
```

### Tailscale в k8s

```yaml
# k8s/deployments/router-with-tailscale.yaml

apiVersion: apps/v1
kind: Deployment
metadata:
  name: contextrouter
spec:
  template:
    spec:
      containers:
      - name: router
        image: contextunity/router:latest
        env:
        - name: TAILSCALE_HOSTNAME
          value: "router.contextunity.ts.net"
      # Tailscale sidecar
      - name: tailscale
        image: tailscale/tailscale:latest
        env:
        - name: TS_AUTHKEY
          valueFrom:
            secretKeyRef:
              name: tailscale-auth
              key: authkey
```

## Централізований деплой через Pulumi

### Pulumi структура

```python
# contextworkshop/cicd/proxmox-k8s/__main__.py

def main():
    """Головна Pulumi програма для деплою інфраструктури."""
    
    config = pulumi.Config()
    environment = config.require("environment")  # dev, stage, prod
    
    # 1. k3s кластер
    cluster = k8s_cluster.create_cluster(environment)
    
    # 2. Tailscale
    tailscale = tailscale.setup(cluster, environment)
    
    # 3. Інфраструктура
    infrastructure.deploy(
        cluster=cluster,
        tailscale=tailscale,
        environment=environment,
        versions=config.get_object("versions"),
    )
    
    # 4. Security сервіси
    security.deploy(
        cluster=cluster,
        tailscale=tailscale,
        router_endpoint=infrastructure.router_endpoint,
    )
    
    # 5. Проекти (опціонально)
    if config.get_bool("deploy_projects", False):
        projects.deploy(
            cluster=cluster,
            router_endpoint=infrastructure.router_endpoint,
        )
```

### Версіонування

```python
# Pulumi config для різних середовищ

# Pulumi.dev.yaml
config:
  proxmox-k8s:environment: dev
  proxmox-k8s:versions:
    router: dev-latest
    brain: dev-latest
    worker: dev-latest

# Pulumi.prod.yaml
config:
  proxmox-k8s:environment: prod
  proxmox-k8s:versions:
    router: v1.2.3
    brain: v1.1.0
    worker: v1.0.5
```

## Детальний механізм автореєстрації тулзів

### Протокол реєстрації тулзів

#### gRPC Service для реєстрації тулзів

```protobuf
// contextcore/protos/tool_registry.proto

service ToolRegistryService {
    // Реєстрація тулзів від сервісу
    rpc RegisterTools(RegisterToolsRequest) returns (RegisterToolsResponse);
    
    // Список тулзів від сервісу
    rpc ListTools(ListToolsRequest) returns (ListToolsResponse);
    
    // Health check
    rpc Health(HealthRequest) returns (HealthResponse);
}

message RegisterToolsRequest {
    string service_name = 1;  // "shield", "zero", "worker"
    string service_endpoint = 2;  // "shield.contextunity.ts.net:50052"
    repeated ToolInfo tools = 3;
}

message ToolInfo {
    string name = 1;
    string description = 2;
    string input_schema = 3;  // JSON schema
    repeated string capabilities = 4;  // ["filter", "audit"]
}

message RegisterToolsResponse {
    bool success = 1;
    int32 registered_count = 2;
}
```

#### ContextShield реєструє тулзи

```python
# contextshield/src/contextshield/service/tool_registry.py

import grpc
from contextcore import tool_registry_pb2_grpc, tool_registry_pb2

class ShieldToolRegistryService(tool_registry_pb2_grpc.ToolRegistryServiceServicer):
    """Сервіс реєстрації тулзів від ContextShield."""
    
    async def ListTools(self, request, context):
        """Повертає список тулзів від Shield."""
        
        tools = [
            tool_registry_pb2.ToolInfo(
                name="filter_prompt",
                description="Filter prompt for injection attacks",
                input_schema=json.dumps({
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"}
                    }
                }),
                capabilities=["filter", "security"],
            ),
            tool_registry_pb2.ToolInfo(
                name="detect_pii",
                description="Detect PII in text",
                capabilities=["detect", "security"],
            ),
            tool_registry_pb2.ToolInfo(
                name="audit_request",
                description="Audit request for security",
                capabilities=["audit", "security"],
            ),
        ]
        
        return tool_registry_pb2.ListToolsResponse(tools=tools)

# При старті Shield
async def serve():
    server = grpc.aio.server()
    tool_registry_pb2_grpc.add_ToolRegistryServiceServicer_to_server(
        ShieldToolRegistryService(), server
    )
    server.add_insecure_port("[::]:50052")
    await server.start()
```

#### Router знаходить тулзи від сервісів

```python
# contextrouter/modules/tools/service_discovery.py

import asyncio
import logging
import grpc
from contextcore import tool_registry_pb2_grpc, tool_registry_pb2
from contextrouter.modules.tools import register_tool
from langchain_core.tools import BaseTool

logger = logging.getLogger(__name__)

class RemoteToolWrapper(BaseTool):
    """Wrapper для тулза від remote сервісу."""
    
    def __init__(
        self,
        service_endpoint: str,
        tool_name: str,
        description: str,
        input_schema: dict,
    ):
        self.service_endpoint = service_endpoint
        self.tool_name = tool_name
        self._channel = None
        self._stub = None
        
        super().__init__(
            name=f"{tool_name}",
            description=description,
        )
    
    async def _arun(self, **kwargs):
        """Виконання тулза через gRPC."""
        if not self._channel:
            self._channel = grpc.aio.insecure_channel(self.service_endpoint)
            # Отримуємо stub залежно від сервісу
            if "shield" in self.service_endpoint:
                from contextshield import shield_pb2_grpc
                self._stub = shield_pb2_grpc.ShieldServiceStub(self._channel)
            elif "zero" in self.service_endpoint:
                from contextzero import zero_pb2_grpc
                self._stub = zero_pb2_grpc.ZeroServiceStub(self._channel)
        
        # Виклик тулза через gRPC
        request = {"tool_name": self.tool_name, **kwargs}
        response = await self._stub.ExecuteTool(request)
        return response.result


async def discover_service_tools(service_endpoint: str) -> list[BaseTool]:
    """Discover tools from remote service via gRPC."""
    
    try:
        async with grpc.aio.insecure_channel(service_endpoint) as channel:
            stub = tool_registry_pb2_grpc.ToolRegistryServiceStub(channel)
            
            # Запит списку тулзів
            request = tool_registry_pb2.ListToolsRequest()
            response = await stub.ListTools(request)
            
            # Створення wrapper тулзів
            tools = []
            for tool_info in response.tools:
                wrapper = RemoteToolWrapper(
                    service_endpoint=service_endpoint,
                    tool_name=tool_info.name,
                    description=tool_info.description,
                    input_schema=json.loads(tool_info.input_schema),
                )
                tools.append(wrapper)
                logger.info(f"Discovered tool: {tool_info.name} from {service_endpoint}")
            
            return tools
            
    except Exception as e:
        logger.error(f"Failed to discover tools from {service_endpoint}: {e}")
        return []


async def discover_all_service_tools():
    """Discover tools from all registered services."""
    
    # Список сервісів з конфігурації або Tailscale discovery
    services = [
        "shield.contextunity.ts.net:50052",
        "zero.contextunity.ts.net:50053",
        "worker.contextunity.ts.net:50054",
        "commerce.contextunity.ts.net:50055",  # Commerce
    ]
    
    all_tools = []
    
    # Паралельний discovery
    tasks = [discover_service_tools(endpoint) for endpoint in services]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    for result in results:
        if isinstance(result, list):
            all_tools.extend(result)
        elif isinstance(result, Exception):
            logger.warning(f"Service discovery failed: {result}")
    
    # Реєстрація тулзів
    for tool in all_tools:
        register_tool(tool)
    
    logger.info(f"Registered {len(all_tools)} tools from services")
    return all_tools
```

#### Router при старті знаходить тулзи

```python
# contextrouter/service/server.py

async def serve():
    """Start the gRPC server for Router Service."""
    config = load_shared_config_from_env()
    setup_logging(config=config, service_name="contextrouter")
    
    # 1. Сканування плагінів (локальні тулзи)
    plugin_dir = Path("plugins")
    scan(plugin_dir)
    
    # 2. Discovery тулзів від сервісів через Tailscale
    await discover_all_service_tools()
    
    # 3. Ініціалізація Dispatcher Service
    # Граф автоматично знаходить всі тулзи через discover_all_tools()
    dispatcher = DispatcherService()
    
    # 4. Запуск gRPC сервера
    server = grpc.aio.server()
    router_pb2_grpc.add_RouterServiceServicer_to_server(dispatcher, server)
    
    port = os.getenv("ROUTER_PORT", "50050")
    server.add_insecure_port(f"[::]:{port}")
    
    logger.info(f"Router Service starting on :{port}")
    logger.info(f"Dispatcher Graph loaded with {len(discover_all_tools())} tools")
    
    await server.start()
    await server.wait_for_termination()
```

### Tailscale Discovery для сервісів

```python
# contextrouter/modules/tools/tailscale_discovery.py

import subprocess
import json
import logging

logger = logging.getLogger(__name__)

async def discover_services_via_tailscale() -> list[str]:
    """Discover services via Tailscale MagicDNS."""
    
    # Tailscale status показує всі підключені peer-и
    result = subprocess.run(
        ["tailscale", "status", "--json"],
        capture_output=True,
        text=True,
    )
    
    status = json.loads(result.stdout)
    
    # Знаходимо сервіси з префіксом contextunity
    services = []
    for peer_name, peer_info in status.get("Peer", {}).items():
        if "contextunity" in peer_name.lower():
            # Перевіряємо чи є gRPC порт
            if "5005" in str(peer_info):  # gRPC порти: 50050-50059
                services.append(f"{peer_name}:50052")  # Припускаємо порт
    
    return services
```

### Заміщення графа (локальний імпорт)

```python
# contextrouter/cortex/graphs/dispatcher.py

def build_graph(graph_name: str | None = None):
    """Build graph with optional override."""
    
    # Якщо передано graph_name - використати його
    if graph_name:
        if graph_name in graph_registry:
            return graph_registry.get(graph_name)()
        else:
            raise ValueError(f"Graph '{graph_name}' not found")
    
    # За замовчуванням - Dispatcher Graph
    return build_dispatcher_graph()

# Використання в проекті
from contextrouter.cortex.graphs.dispatcher import build_graph

# За замовчуванням - Dispatcher Graph
graph = build_graph()

# Або замінити на інший граф
custom_graph = build_graph("rag_retrieval")
```

### Локальний імпорт роутера як пакету

```python
# projects/nszu/src/nszu/router.py

from contextrouter import RouterClient
from contextrouter.cortex.graphs.dispatcher import build_graph

class NSZURouter:
    """Локальний роутер для проекту."""
    
    def __init__(self):
        # Підключення до remote Router
        self.remote_router = RouterClient(
            endpoint="router.contextunity.ts.net:50051",
            mode="grpc",
        )
        
        # Або локальний граф (заміщення)
        self.local_graph = build_graph("dispatcher")  # Завжди Dispatcher
    
    async def process(self, message: str):
        """Обробка через remote або local граф."""
        
        # Використовуємо remote Router
        result = await self.remote_router.invoke_dispatcher(
            messages=[{"role": "user", "content": message}],
            session_id="nszu_session",
        )
        
        return result
```

## Схема потоку даних

### Повний цикл обробки запиту

```
1. Користувач → Project (nszu.contextunity.com)
   ↓ HTTP Request
   
2. Project отримує запит
   ↓
   Project викликає Router через gRPC (Tailscale)
   router.contextunity.ts.net:50051
   ↓
   ExecuteDispatcher(ContextUnit)
   
3. Router → Dispatcher Graph
   ↓
   Dispatcher Graph обробляє:
   - Agent Node: LLM вирішує які тулзи використати
   - Security Guard: Перевіряє дозволи
   - Tool Node: Виконує тулзи
   
4. Якщо потрібен Brain:
   Router → Brain через gRPC (Tailscale)
   brain.contextunity.ts.net:50051
   ↓
   Search(ContextUnit)
   ↓
   Brain повертає ContextUnit з результатами
   
5. Якщо потрібен Shield (фільтрація):
   Router → Shield через gRPC (Tailscale)
   shield.contextunity.ts.net:50052
   ↓
   Filter(ContextUnit)
   ↓
   Shield повертає відфільтрований ContextUnit
   
6. Якщо потрібен Worker (важкі агенти):
   Router → Worker через gRPC (Tailscale)
   worker.contextunity.ts.net:50054
   ↓
   ExecuteCode(ContextUnit)
   ↓
   Worker виконує код в Docker/k3s
   ↓
   Worker повертає результат
   
7. Dispatcher Graph формує фінальну відповідь
   ↓
   Router повертає ContextUnit проекту
   
8. Project повертає результат користувачу
   ↓ HTTP Response
```

### Приклад: Запит з використанням Brain та Shield

```python
# Користувач: "Знайди інформацію про Python async"

# 1. Project → Router
result = await router_client.invoke_dispatcher(
    messages=[{"role": "user", "content": "Знайди інформацію про Python async"}],
    session_id="user_123",
    platform="nszu",
)

# 2. Dispatcher Graph вирішує:
# - Потрібен Brain для пошуку
# - Потрібен Shield для фільтрації

# 3. Router викликає Brain
brain_results = await brain_client.search(
    query="Python async",
    limit=5,
)

# 4. Router викликає Shield для фільтрації
filtered_results = await shield_client.filter(
    content=brain_results,
)

# 5. Dispatcher Graph формує відповідь
# LLM обробляє результати та формує відповідь

# 6. Router повертає результат проекту
return result  # "Python async дозволяє..."
```

## Worker як Tool Router - детальна реалізація

### Worker публікує середовища виконання

```python
# contextworker/src/contextworker/tools/execution.py

from langchain_core.tools import tool
from contextrouter.modules.tools import register_tool
from contextcore import ContextUnit

@tool
async def execute_in_docker(
    code: str,
    image: str = "python:3.11",
    timeout: int = 30,
) -> dict:
    """Execute code in Docker container.
    
    Args:
        code: Code to execute
        image: Docker image to use
        timeout: Execution timeout in seconds
    
    Returns:
        Execution result with stdout, stderr, exit_code
    """
    from contextworker.environments.docker import DockerExecutor
    
    executor = DockerExecutor()
    result = await executor.execute(
        code=code,
        image=image,
        timeout=timeout,
    )
    
    return {
        "stdout": result.stdout,
        "stderr": result.stderr,
        "exit_code": result.exit_code,
        "execution_time": result.execution_time,
    }

@tool
async def execute_in_k3s(
    code: str,
    namespace: str = "default",
    image: str = "python:3.11",
) -> dict:
    """Execute code in k3s pod.
    
    Args:
        code: Code to execute
        namespace: k3s namespace
        image: Container image
    
    Returns:
        Execution result
    """
    from contextworker.environments.k3s import K3sExecutor
    
    executor = K3sExecutor()
    result = await executor.execute(
        code=code,
        namespace=namespace,
        image=image,
    )
    
    return result

@tool
async def run_temporal_workflow(
    workflow_type: str,
    payload: dict,
) -> dict:
    """Run Temporal workflow.
    
    Args:
        workflow_type: Type of workflow (harvest, transform, etc.)
        payload: Workflow payload
    
    Returns:
        Workflow result
    """
    from contextworker.core.worker import start_workflow
    
    result = await start_workflow(
        workflow_type=workflow_type,
        payload=payload,
    )
    
    return result

@tool
async def deploy_via_pulumi(
    stack_name: str,
    program_path: str,
    config: dict,
) -> dict:
    """Deploy infrastructure via Pulumi.
    
    Args:
        stack_name: Pulumi stack name
        program_path: Path to Pulumi program
        config: Stack configuration
    
    Returns:
        Deployment result
    """
    from contextworker.environments.pulumi import PulumiExecutor
    
    executor = PulumiExecutor()
    result = await executor.deploy(
        stack_name=stack_name,
        program_path=program_path,
        config=config,
    )
    
    return result

# Реєстрація тулзів при імпорті модуля
register_tool(execute_in_docker)
register_tool(execute_in_k3s)
register_tool(run_temporal_workflow)
register_tool(deploy_via_pulumi)
```

### Worker Tool Router

```python
# contextworker/src/contextworker/tool_router.py

class WorkerToolRouter:
    """Router для важких агентів та виконання коду."""
    
    def __init__(self):
        self.docker_executor = DockerExecutor()
        self.k3s_executor = K3sExecutor()
        self.temporal_client = TemporalClient()
        self.pulumi_executor = PulumiExecutor()
    
    async def route_tool_call(self, tool_name: str, **kwargs):
        """Маршрутизує виклик тулза до відповідного середовища."""
        
        if tool_name == "execute_in_docker":
            return await self.docker_executor.execute(**kwargs)
        
        elif tool_name == "execute_in_k3s":
            return await self.k3s_executor.execute(**kwargs)
        
        elif tool_name == "run_temporal_workflow":
            return await self.temporal_client.start_workflow(**kwargs)
        
        elif tool_name == "deploy_via_pulumi":
            return await self.pulumi_executor.deploy(**kwargs)
        
        else:
            raise ValueError(f"Unknown tool: {tool_name}")
```

### Worker реєструє тулзи через gRPC

```python
# contextworker/src/contextworker/service/tool_registry.py

import grpc
from contextcore import tool_registry_pb2_grpc, tool_registry_pb2

class WorkerToolRegistryService(tool_registry_pb2_grpc.ToolRegistryServiceServicer):
    """Сервіс реєстрації тулзів від Worker."""
    
    async def ListTools(self, request, context):
        """Повертає список тулзів від Worker."""
        
        tools = [
            tool_registry_pb2.ToolInfo(
                name="execute_in_docker",
                description="Execute code in Docker container",
                capabilities=["execution", "docker"],
            ),
            tool_registry_pb2.ToolInfo(
                name="execute_in_k3s",
                description="Execute code in k3s pod",
                capabilities=["execution", "k3s"],
            ),
            tool_registry_pb2.ToolInfo(
                name="run_temporal_workflow",
                description="Run Temporal workflow",
                capabilities=["workflow", "temporal"],
            ),
            tool_registry_pb2.ToolInfo(
                name="deploy_via_pulumi",
                description="Deploy infrastructure via Pulumi",
                capabilities=["deployment", "pulumi"],
            ),
        ]
        
        return tool_registry_pb2.ListToolsResponse(tools=tools)

# При старті Worker
async def serve():
    server = grpc.aio.server()
    
    # Tool Registry Service
    tool_registry_pb2_grpc.add_ToolRegistryServiceServicer_to_server(
        WorkerToolRegistryService(), server
    )
    
    # Worker Service (для виконання)
    worker_pb2_grpc.add_WorkerServiceServicer_to_server(
        WorkerService(), server
    )
    
    server.add_insecure_port("[::]:50054")
    await server.start()
```

## Конфігурація для різних середовищ

### Dev Environment

```toml
# config/dev.toml

[infrastructure]
environment = "dev"

[infrastructure.router]
endpoint = "router-dev.contextunity.ts.net:50051"
version = "dev-latest"

[infrastructure.brain]
endpoint = "brain-dev.contextunity.ts.net:50051"
version = "dev-latest"

[infrastructure.worker]
endpoint = "worker-dev.contextunity.ts.net:50054"
version = "dev-latest"

[infrastructure.shield]
endpoint = "shield-dev.contextunity.ts.net:50052"
version = "dev-latest"

[infrastructure.zero]
endpoint = "zero-dev.contextunity.ts.net:50053"
version = "dev-latest"

[projects.nszu]
public_domain = "nszu-dev.contextunity.com"
router_endpoint = "router-dev.contextunity.ts.net:50051"
```

### Prod Environment

```toml
# config/prod.toml

[infrastructure]
environment = "prod"

[infrastructure.router]
endpoint = "router.contextunity.ts.net:50051"
version = "v1.2.3"

[infrastructure.brain]
endpoint = "brain.contextunity.ts.net:50051"
version = "v1.1.0"

[infrastructure.worker]
endpoint = "worker.contextunity.ts.net:50054"
version = "v1.0.5"

[infrastructure.shield]
endpoint = "shield.contextunity.ts.net:50052"
version = "v1.0.0"

[infrastructure.zero]
endpoint = "zero.contextunity.ts.net:50053"
version = "v1.0.0"

[projects.nszu]
public_domain = "nszu.contextunity.com"
router_endpoint = "router.contextunity.ts.net:50051"
```

## Pulumi деплой для різних середовищ

```python
# contextworkshop/cicd/proxmox-k8s/__main__.py

def main():
    config = pulumi.Config()
    environment = config.require("environment")  # dev, stage, prod
    
    # Версії з конфігурації
    versions = config.get_object("versions", {})
    
    # Деплой інфраструктури
    infrastructure.deploy(
        environment=environment,
        router_version=versions.get("router", "dev-latest"),
        brain_version=versions.get("brain", "dev-latest"),
        worker_version=versions.get("worker", "dev-latest"),
    )
    
    # Деплой security сервісів
    security.deploy(
        environment=environment,
        shield_version=versions.get("shield", "dev-latest"),
        zero_version=versions.get("zero", "dev-latest"),
    )
```

### Використання

```bash
# Dev
pulumi stack select dev
pulumi config set environment dev
pulumi config set versions.router dev-latest
pulumi up

# Prod
pulumi stack select prod
pulumi config set environment prod
pulumi config set versions.router v1.2.3
pulumi up
```

## Worker як Tool Router - Як це працює

### Поточна реалізація

**Worker зараз працює тільки з Temporal:**
- Запускає Temporal workers для workflows/activities
- gRPC WorkerService для тригерів workflows
- Немає підтримки Docker/k3s/Pulumi

### Розширення для підтримки всіх середовищ

**Що потрібно додати:**

1. **Execution Environments Layer**:
   - `DockerExecutor` - виконання коду в Docker контейнерах
   - `K3sExecutor` - виконання в k3s pods через Jobs
   - `PulumiExecutor` - деплой інфраструктури через Pulumi
   - `TemporalExecutor` - вже є

2. **gRPC Services**:
   - `ExecutionService` - для виконання коду в різних середовищах
   - `ToolRegistryService` - для реєстрації тулзів в Router
   - `WorkerService` - для Temporal workflows (вже є)

3. **LangChain Tools**:
   - `execute_in_docker` - tool для Docker
   - `execute_in_k3s` - tool для k3s
   - `deploy_via_pulumi` - tool для Pulumi
   - `run_temporal_workflow` - tool для Temporal (вже є)

4. **Конфігурація та деплой**:
   - WorkerConfig з налаштуваннями для всіх середовищ
   - Docker Compose для локальної розробки
   - k8s Deployment з ServiceAccount та RBAC
   - Pulumi для централізованого деплою

**Детальна реалізація:** Див. `plans/net/worker-execution-environments.md`

### Як це працює разом

```
1. Router отримує запит з викликом тулза execute_in_docker
   ↓
2. Router знаходить тулз через ToolRegistryService від Worker
   ↓
3. Router викликає тулз через gRPC ExecutionService
   ↓
4. Worker виконує код в Docker контейнері
   ↓
5. Worker повертає результат Router
   ↓
6. Router повертає результат користувачу
```

## ContextCommerce як окремий сервіс

### Перебудова з локального імпорту

**Поточна ситуація:**
- Commerce локально імпортує Router (`from contextrouter.cortex.graphs.commerce import build_commerce_graph`)
- Traverse залежить від локального Commerce

**Нова архітектура:**
- Commerce стає окремим мікросервісом з gRPC API
- Публікує тулзи через ToolRegistryService
- Доступний через Tailscale: `commerce.contextunity.ts.net:50055`
- Traverse підключається до Commerce через Tailscale

**Детальна реалізація:** Див. `plans/net/commerce-service-architecture.md`

## Підключення проектів до інфраструктури

### Traverse (e-commerce)

**Архітектура:**
```
Traverse (Cloudflare Tunnel)
  ↓ Tailscale
Commerce Service (commerce.ts.net:50055)
  ↓ Tailscale
Router (router.ts.net:50051) → Brain (brain.ts.net:50051)
```

**Підключення:**
- Traverse → Commerce через Tailscale для операцій з товарами
- Commerce → Router через Tailscale для AI операцій (enrich, match, generate)
- Router → Brain через Tailscale для taxonomy

### NSZU Report Analyst (медичний аналіз)

**Архітектура:**
```
NSZU (Cloudflare Tunnel)
  ↓ Tailscale
Router (router.ts.net:50051) → Brain (brain.ts.net:50051)
```

**Підключення:**
- NSZU → Router через Tailscale для SQL аналізу
- Router використовує SQL тулзи через Dispatcher Graph
- Router → Brain для контексту

### PinkPony (news agency)

**Архітектура:**
```
PinkPony (Cloudflare Tunnel)
  ↓ Tailscale
Worker (worker.ts.net:50054) → Router (router.ts.net:50051) → Brain (brain.ts.net:50051)
```

**Підключення:**
- PinkPony → Worker через Tailscale для Temporal workflows
- Worker → Router через Tailscale для news_engine графа
- Router → Brain для deduplication

### Інші проекти

**Command-PM, Ethical Stylist, Second Brain, Values in Action:**
- Всі підключаються до Router через Tailscale
- Router автоматично знаходить всі доступні тулзи
- Кожен проект має свій `tenant_id` для ізоляції

## Підсумок архітектури

### Інфраструктура (завжди онлайн)

- **ContextRouter**: Dispatcher Graph завжди активний, автоматично знаходить всі тулзи
- **ContextBrain**: Knowledge store, завжди доступний через Tailscale
- **ContextWorker**: Tool router для важких агентів, публікує середовища виконання

### Domain сервіси (публікують тулзи)

- **ContextCommerce**: Публікує тулзи для обогащення товарів (enrich, match, generate, sync) через gRPC ToolRegistryService
  - Доступний через Tailscale: `commerce.contextunity.ts.net:50055`
  - gRPC CommerceService для операцій з товарами
  - Traverse підключається до Commerce через Tailscale

### Security сервіси (публікують тулзи)

- **ContextShield**: Публікує тулзи для фільтрації та аудиту через gRPC ToolRegistryService
- **ContextZero**: Публікує тулзи для анонімізації через gRPC ToolRegistryService

### Проекти (підключаються до інфраструктури)

**Traverse** (e-commerce):
- Публічний через Cloudflare Tunnel: `traverse.contextunity.com`
- Підключається до Commerce через Tailscale: `commerce.contextunity.ts.net:50055`
- Підключається до Router через Tailscale для AI операцій
- Підключається до Brain через Tailscale для taxonomy

**NSZU Report Analyst** (медичний аналіз):
- Публічний через Cloudflare Tunnel: `nszu.contextunity.com`
- Підключається до Router через Tailscale для SQL аналізу
- Використовує Dispatcher Graph з SQL тулзами

**PinkPony** (news agency):
- Публічний через Cloudflare Tunnel: `pinkpony.contextunity.com`
- Підключається до Router через Tailscale для news_engine графа
- Використовує Worker для Temporal workflows

**Інші проекти** (command-pm, ethical_stylist, second_brain, values_in_action):
- Всі підключаються до Router через Tailscale
- Router автоматично використовує всі доступні тулзи
- Кожен проект має свій `tenant_id` для ізоляції

### Автореєстрація

1. **При старті Router**: 
   - Сканує плагіни (локальні тулзи)
   - Знаходить сервіси через Tailscale discovery
   - Запитує тулзи від сервісів через gRPC ToolRegistryService
   - Реєструє всі тулзи в `_tool_registry`
   
2. **Dispatcher Graph**: 
   - Автоматично знаходить всі тулзи через `discover_all_tools()`
   - Включає локальні тулзи + тулзи від сервісів
   
3. **Сервіси**: 
   - Публікують тулзи через gRPC ToolRegistryService
   - Router автоматично знаходить їх при старті
   
4. **Проекти**: 
   - Підключаються до Router через Tailscale
   - Router використовує всі доступні тулзи (локальні + від сервісів)

### Версіонування

- **k8s Namespaces**: dev, stage, prod
- **Image tags**: dev-latest, stage-v1.2.3, v1.2.3
- **Tailscale hostnames**: 
  - Router: `router-dev.ts.net`, `router-stage.ts.net`, `router.ts.net`
  - Brain: `brain-dev.ts.net`, `brain-stage.ts.net`, `brain.ts.net`
  - Worker: `worker-dev.ts.net`, `worker-stage.ts.net`, `worker.ts.net`
  - Commerce: `commerce-dev.ts.net`, `commerce-stage.ts.net`, `commerce.ts.net`
  - Shield: `shield-dev.ts.net`, `shield-stage.ts.net`, `shield.ts.net`
  - Zero: `zero-dev.ts.net`, `zero-stage.ts.net`, `zero.ts.net`

### Заміщення графа

- **За замовчуванням**: Dispatcher Graph (завжди активний)
- **Локальний імпорт**: Можна замінити через `build_graph("custom_graph")`
- **Проекти**: Використовують remote Router або локальний граф

## Unified Memory Governance & Administration

### 5-рівнева пам'ять ContextBrain

Всі проекти використовують ContextBrain для узгодження пам'яті та трейсів:

1. **Semantic Memory** (Postgres, pgvector) - стабільні знання про світ/підприємство
2. **Episodic Memory** (Postgres, pgvector) - "Що сталося недавно?" per user + session (30 днів retention)
3. **Entity Memory** (Postgres) - постійні факти про користувача (preferences, goals)
4. **Procedural Memory** (Postgres, pgvector) - tool registry для динамічного пошуку тулзів
5. **Working Memory** (Redis) - швидкий mutable state для поточного thread (LangGraph checkpointing)

**Координація пам'яті:**
- Router → Brain: Semantic search, episodic memory, tool registry
- Commerce → Brain: Taxonomy, product classification, KG relations
- Worker → Brain: Workflow state, episodic events
- Projects → Brain: User facts, session memory

**Trace coordination:**
- Кожен ContextUnit має `trace_id` для distributed tracing
- Chain of Thought зберігається в `chain_of_thought` field
- Provenance tracking через `provenance` field

### Налаштування прав для агентів

**Система прав на основі ContextToken:**
- **AgentPermissionConfig** - конфігурація прав для кожного агента
- **AgentRegistry** - централізований реєстр агентів та їх прав
- **Predefined roles** - ADMIN, OPERATOR, ANALYST, VIEWER, AGENT
- **Service permissions** - права для кожного сервісу (router:execute, brain:read, etc.)
- **Tool-level permissions** - allowed_tools / denied_tools для кожного агента

**Конфігурація для кожного сервісу:**
- Router: dispatcher, gardener, matcher агенти
- Commerce: gardener, matcher, lexicon агенти
- Worker: executor агент
- Brain: memory_manager агент
- Shield: filter агент
- Zero: redactor агент

### Зони відповідальності

**Чіткі зони відповідальності для кожного сервісу:**
- **Router**: Оркестрація AI агентів, маршрутизація, Dispatcher Graph
- **Commerce**: Управління каталогом, обогащення (Gardener), матчинг (Matcher), генерація (Lexicon)
- **Worker**: Виконання workflows, середовища виконання (Docker/k3s/Pulumi)
- **Brain**: Управління 5-рівневою пам'яттю, RAG, Knowledge Graph, Taxonomy
- **Shield**: Фільтрація prompt injection, валідація, аудит
- **Zero**: Redaction PII, anonymization, privacy proxy

### Адміністративний API

**ContextUnity Admin Service** (port 50056):
- `GetServiceHealth` - стан всіх сервісів
- `GetMemoryStats` - статистика пам'яті по рівнях
- `ListAgents` - список агентів з правами
- `UpdateAgentPermissions` - оновлення прав агентів
- `GetTraceDetails` - деталі trace через всі сервіси

**Моніторинг:**
- **ServiceHealthMonitor** - перевірка стану сервісів через gRPC Health
- **MemoryStatsCollector** - збір статистики пам'яті з Brain
- **TraceCoordinator** - координація trace через всі сервіси

### ContextUnity Dashboard

**Дашборд для адміністрації:**
- **Service Health Panel** - стан всіх сервісів (real-time)
- **Memory Statistics** - статистика по рівнях пам'яті
- **Agent Management** - управління правами агентів
- **Trace Viewer** - перегляд trace через всі сервіси
- **Configuration Management** - конфігурація сервісів

**Доступ:** `unity.contextunity.com` (Cloudflare Tunnel + Access)

**Детальна реалізація:** Див. `plans/net/unified-memory-governance.md`
