# ContextCommerce як окремий сервіс - Архітектура перебудови

Детальний план перебудови ContextCommerce з локального імпорту Router на окремий мікросервіс з gRPC інтеграцією.

## Поточна ситуація

### Зараз Commerce локально імпортує Router

```python
# contextcommerce/src/modules/gardener/activities.py

@activity.defn
async def call_gardener_graph(...):
    """Call Gardener graph for enrichment."""
    
    # Try direct import (Commerce context)
    try:
        from graphs.commerce import build_commerce_graph
        graph = build_commerce_graph()
    except ImportError:
        # Fallback to Router registry
        try:
            from contextrouter.cortex.graphs import compile_graph
            graph = compile_graph("commerce")
        except (ImportError, KeyError) as e:
            logger.error(f"Commerce graph not available: {e}")
            return {"results": {}, "errors": {...}}
```

**Проблеми:**
- Commerce залежить від локального імпорту Router
- Немає чіткого розділення між сервісами
- Traverse залежить від локального Commerce

## Нова архітектура

### ContextCommerce як окремий мікросервіс

```
┌─────────────────────────────────────────────────────────────┐
│              Infrastructure Services (Tailscale)           │
│                                                             │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐    │
│  │ ContextRouter│  │ ContextBrain │  │ Context      │    │
│  │              │  │              │  │ Worker       │    │
│  │ router.ts.net│  │ brain.ts.net │  │ worker.ts.net│    │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘    │
│         │                  │                  │            │
│         └──────────────────┴──────────────────┘            │
│                  Tailscale Mesh                               │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐  │
│  │      Domain Services (Tailscale)                    │  │
│  │      (Публікують тулзи для роутера)                │  │
│  ├─────────────────────────────────────────────────────┤  │
│  │                                                      │  │
│  │  ┌──────────────┐  ┌──────────────┐               │  │
│  │  │ Context      │  │ ContextShield│               │  │
│  │  │ Commerce     │  │              │               │  │
│  │  │              │  │ shield.ts.net│               │  │
│  │  │ commerce.ts. │  │ :50052       │               │  │
│  │  │ net:50055    │  │              │               │  │
│  │  │              │  │              │               │  │
│  │  │ Публікує:    │  │ Публікує:    │               │  │
│  │  │ - enrich     │  │ - filter     │               │  │
│  │  │ - match      │  │ - validate   │               │  │
│  │  │ - generate   │  │ - audit      │               │  │
│  │  │ - sync       │  │              │               │  │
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
│  │      (Публічні, підключаються до сервісів)        │  │
│  ├─────────────────────────────────────────────────────┤  │
│  │                                                      │  │
│  │  ┌──────────────┐              ┌──────────────┐    │  │
│  │  │   Traverse   │              │     NSZU     │    │  │
│  │  │              │              │              │    │  │
│  │  │ traverse.    │              │ nszu.        │    │  │
│  │  │ contextunity │              │ contextunity │    │  │
│  │  │ .com         │              │ .com         │    │  │
│  │  │              │              │              │    │  │
│  │  │ Підключення: │              │ Підключення: │    │  │
│  │  │ - Commerce   │              │ - Router     │    │  │
│  │  │   (Tailscale)│              │   (Tailscale)│    │  │
│  │  │ - Router     │              │ - Brain      │    │  │
│  │  │   (Tailscale)│              │   (Tailscale)│    │  │
│  │  │ - Brain      │              │              │    │  │
│  │  │   (Tailscale)│              │              │    │  │
│  │  └──────────────┘              └──────────────┘    │  │
│  │                                                      │  │
│  └─────────────────────────────────────────────────────┘  │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

## Реалізація Commerce як сервісу

### 1. gRPC Service для Commerce

```python
# contextcommerce/src/contextcommerce/service/commerce_service.py

import grpc
import logging
from contextcore import ContextUnit, commerce_pb2_grpc, commerce_pb2
from contextcommerce.modules.gardener import enrich_products
from contextcommerce.modules.matcher import match_products
from contextcommerce.modules.lexicon import generate_content
from contextcommerce.modules.sync import sync_to_horoshop

logger = logging.getLogger(__name__)


class CommerceService(commerce_pb2_grpc.CommerceServiceServicer):
    """gRPC service for Commerce operations."""
    
    async def EnrichProducts(self, request, context):
        """Enrich products via Gardener."""
        unit = ContextUnit.from_protobuf(request)
        
        product_ids = unit.payload.get("product_ids", [])
        tenant_id = unit.payload.get("tenant_id")
        
        result = await enrich_products(
            product_ids=product_ids,
            tenant_id=tenant_id,
        )
        
        response_unit = ContextUnit(
            payload=result,
            provenance=["commerce:enrich"],
        )
        
        return response_unit.to_protobuf()
    
    async def MatchProducts(self, request, context):
        """Match products via Matcher."""
        unit = ContextUnit.from_protobuf(request)
        
        dealer_product_ids = unit.payload.get("dealer_product_ids", [])
        tenant_id = unit.payload.get("tenant_id")
        
        result = await match_products(
            dealer_product_ids=dealer_product_ids,
            tenant_id=tenant_id,
        )
        
        response_unit = ContextUnit(
            payload=result,
            provenance=["commerce:match"],
        )
        
        return response_unit.to_protobuf()
    
    async def GenerateContent(self, request, context):
        """Generate content via Lexicon."""
        unit = ContextUnit.from_protobuf(request)
        
        product_ids = unit.payload.get("product_ids", [])
        content_type = unit.payload.get("content_type", "description")
        tenant_id = unit.payload.get("tenant_id")
        
        result = await generate_content(
            product_ids=product_ids,
            content_type=content_type,
            tenant_id=tenant_id,
        )
        
        response_unit = ContextUnit(
            payload=result,
            provenance=["commerce:generate"],
        )
        
        return response_unit.to_protobuf()
    
    async def SyncToHoroshop(self, request, context):
        """Sync products to Horoshop."""
        unit = ContextUnit.from_protobuf(request)
        
        product_ids = unit.payload.get("product_ids", [])
        tenant_id = unit.payload.get("tenant_id")
        
        result = await sync_to_horoshop(
            product_ids=product_ids,
            tenant_id=tenant_id,
        )
        
        response_unit = ContextUnit(
            payload=result,
            provenance=["commerce:sync"],
        )
        
        return response_unit.to_protobuf()
```

### 2. Tool Registry Service для Commerce

```python
# contextcommerce/src/contextcommerce/service/tool_registry.py

import grpc
import logging
from contextcore import tool_registry_pb2_grpc, tool_registry_pb2

logger = logging.getLogger(__name__)


class CommerceToolRegistryService(tool_registry_pb2_grpc.ToolRegistryServiceServicer):
    """Сервіс реєстрації тулзів від Commerce."""
    
    async def ListTools(self, request, context):
        """Повертає список тулзів від Commerce."""
        
        tools = [
            tool_registry_pb2.ToolInfo(
                name="enrich_products",
                description="Enrich products via Gardener (taxonomy, NER, KG)",
                input_schema='''{
                    "type": "object",
                    "properties": {
                        "product_ids": {"type": "array", "items": {"type": "integer"}},
                        "tenant_id": {"type": "string"}
                    },
                    "required": ["product_ids", "tenant_id"]
                }''',
                capabilities=["enrichment", "taxonomy", "ner"],
            ),
            tool_registry_pb2.ToolInfo(
                name="match_products",
                description="Match dealer products to canonical products via Matcher",
                input_schema='''{
                    "type": "object",
                    "properties": {
                        "dealer_product_ids": {"type": "array", "items": {"type": "integer"}},
                        "tenant_id": {"type": "string"}
                    },
                    "required": ["dealer_product_ids", "tenant_id"]
                }''',
                capabilities=["matching", "deduplication"],
            ),
            tool_registry_pb2.ToolInfo(
                name="generate_content",
                description="Generate product content via Lexicon",
                input_schema='''{
                    "type": "object",
                    "properties": {
                        "product_ids": {"type": "array", "items": {"type": "integer"}},
                        "content_type": {"type": "string", "enum": ["description", "title", "meta"]},
                        "tenant_id": {"type": "string"}
                    },
                    "required": ["product_ids", "tenant_id"]
                }''',
                capabilities=["generation", "content"],
            ),
            tool_registry_pb2.ToolInfo(
                name="sync_to_horoshop",
                description="Sync products to Horoshop e-commerce platform",
                input_schema='''{
                    "type": "object",
                    "properties": {
                        "product_ids": {"type": "array", "items": {"type": "integer"}},
                        "tenant_id": {"type": "string"}
                    },
                    "required": ["product_ids", "tenant_id"]
                }''',
                capabilities=["sync", "horoshop"],
            ),
        ]
        
        return tool_registry_pb2.ListToolsResponse(tools=tools)
```

### 3. LangChain Tools для Router

```python
# contextcommerce/src/contextcommerce/tools/commerce_tools.py

from langchain_core.tools import tool
from contextrouter.modules.tools import register_tool
from contextcommerce.service.commerce_client import CommerceClient

commerce_client = CommerceClient(
    endpoint="commerce.contextunity.ts.net:50055",
    mode="grpc",
)


@tool
async def enrich_products(
    product_ids: list[int],
    tenant_id: str,
) -> dict:
    """Enrich products via Gardener (taxonomy, NER, KG).
    
    Args:
        product_ids: List of product IDs to enrich
        tenant_id: Tenant identifier
    
    Returns:
        Enrichment results
    """
    return await commerce_client.enrich_products(
        product_ids=product_ids,
        tenant_id=tenant_id,
    )


@tool
async def match_products(
    dealer_product_ids: list[int],
    tenant_id: str,
) -> dict:
    """Match dealer products to canonical products via Matcher.
    
    Args:
        dealer_product_ids: List of dealer product IDs to match
        tenant_id: Tenant identifier
    
    Returns:
        Matching results
    """
    return await commerce_client.match_products(
        dealer_product_ids=dealer_product_ids,
        tenant_id=tenant_id,
    )


@tool
async def generate_content(
    product_ids: list[int],
    content_type: str = "description",
    tenant_id: str = "default",
) -> dict:
    """Generate product content via Lexicon.
    
    Args:
        product_ids: List of product IDs
        content_type: Type of content (description, title, meta)
        tenant_id: Tenant identifier
    
    Returns:
        Generated content
    """
    return await commerce_client.generate_content(
        product_ids=product_ids,
        content_type=content_type,
        tenant_id=tenant_id,
    )


@tool
async def sync_to_horoshop(
    product_ids: list[int],
    tenant_id: str,
) -> dict:
    """Sync products to Horoshop e-commerce platform.
    
    Args:
        product_ids: List of product IDs to sync
        tenant_id: Tenant identifier
    
    Returns:
        Sync results
    """
    return await commerce_client.sync_to_horoshop(
        product_ids=product_ids,
        tenant_id=tenant_id,
    )


# Реєстрація тулзів при імпорті модуля
register_tool(enrich_products)
register_tool(match_products)
register_tool(generate_content)
register_tool(sync_to_horoshop)
```

### 4. Commerce Client для використання в Router

```python
# contextcommerce/src/contextcommerce/service/commerce_client.py

import grpc
import logging
from contextcore import ContextUnit, commerce_pb2_grpc
from typing import Optional

logger = logging.getLogger(__name__)


class CommerceClient:
    """Client for Commerce gRPC service."""
    
    def __init__(self, endpoint: str, mode: str = "grpc"):
        self.endpoint = endpoint
        self.mode = mode
        self._channel = None
        self._stub = None
    
    async def _ensure_connected(self):
        """Ensure gRPC connection is established."""
        if not self._channel:
            self._channel = grpc.aio.insecure_channel(self.endpoint)
            self._stub = commerce_pb2_grpc.CommerceServiceStub(self._channel)
    
    async def enrich_products(
        self,
        product_ids: list[int],
        tenant_id: str,
    ) -> dict:
        """Enrich products via Gardener."""
        await self._ensure_connected()
        
        unit = ContextUnit(
            payload={
                "product_ids": product_ids,
                "tenant_id": tenant_id,
            },
            provenance=["router:enrich"],
        )
        
        response = await self._stub.EnrichProducts(unit.to_protobuf())
        response_unit = ContextUnit.from_protobuf(response)
        
        return response_unit.payload
    
    async def match_products(
        self,
        dealer_product_ids: list[int],
        tenant_id: str,
    ) -> dict:
        """Match products via Matcher."""
        await self._ensure_connected()
        
        unit = ContextUnit(
            payload={
                "dealer_product_ids": dealer_product_ids,
                "tenant_id": tenant_id,
            },
            provenance=["router:match"],
        )
        
        response = await self._stub.MatchProducts(unit.to_protobuf())
        response_unit = ContextUnit.from_protobuf(response)
        
        return response_unit.payload
    
    async def generate_content(
        self,
        product_ids: list[int],
        content_type: str = "description",
        tenant_id: str = "default",
    ) -> dict:
        """Generate content via Lexicon."""
        await self._ensure_connected()
        
        unit = ContextUnit(
            payload={
                "product_ids": product_ids,
                "content_type": content_type,
                "tenant_id": tenant_id,
            },
            provenance=["router:generate"],
        )
        
        response = await self._stub.GenerateContent(unit.to_protobuf())
        response_unit = ContextUnit.from_protobuf(response)
        
        return response_unit.payload
    
    async def sync_to_horoshop(
        self,
        product_ids: list[int],
        tenant_id: str,
    ) -> dict:
        """Sync products to Horoshop."""
        await self._ensure_connected()
        
        unit = ContextUnit(
            payload={
                "product_ids": product_ids,
                "tenant_id": tenant_id,
            },
            provenance=["router:sync"],
        )
        
        response = await self._stub.SyncToHoroshop(unit.to_protobuf())
        response_unit = ContextUnit.from_protobuf(response)
        
        return response_unit.payload
```

### 5. gRPC Server для Commerce

```python
# contextcommerce/src/contextcommerce/service/server.py

import asyncio
import grpc
import logging
import os
from contextcore import commerce_pb2_grpc, tool_registry_pb2_grpc
from contextcommerce.service.commerce_service import CommerceService
from contextcommerce.service.tool_registry import CommerceToolRegistryService

logger = logging.getLogger(__name__)


async def serve():
    """Start the gRPC server for Commerce Service."""
    server = grpc.aio.server()
    
    # Commerce Service
    commerce_pb2_grpc.add_CommerceServiceServicer_to_server(
        CommerceService(), server
    )
    
    # Tool Registry Service
    tool_registry_pb2_grpc.add_ToolRegistryServiceServicer_to_server(
        CommerceToolRegistryService(), server
    )
    
    port = os.getenv("COMMERCE_GRPC_PORT", "50055")
    server.add_insecure_port(f"[::]:{port}")
    
    logger.info(f"Commerce Service starting on :{port}")
    await server.start()
    await server.wait_for_termination()


if __name__ == "__main__":
    asyncio.run(serve())
```

## Traverse підключається до Commerce

### Traverse Client для Commerce

```python
# projects/traverse/src/traverse/commerce_client.py

from contextcommerce.service.commerce_client import CommerceClient
from contextcore import ContextUnit

class TraverseCommerceClient:
    """Client for Commerce service from Traverse project."""
    
    def __init__(self):
        # Підключення до Commerce через Tailscale
        self.client = CommerceClient(
            endpoint="commerce.contextunity.ts.net:50055",
            mode="grpc",
        )
    
    async def enrich_products(self, product_ids: list[int]):
        """Enrich products via Commerce service."""
        return await self.client.enrich_products(
            product_ids=product_ids,
            tenant_id="traverse",
        )
    
    async def match_products(self, dealer_product_ids: list[int]):
        """Match products via Commerce service."""
        return await self.client.match_products(
            dealer_product_ids=dealer_product_ids,
            tenant_id="traverse",
        )
```

### Оновлення Worker Activities

```python
# contextcommerce/src/modules/gardener/activities.py

@activity.defn
async def call_gardener_graph(
    product_ids: List[int],
    tenant_id: str,
) -> Dict[str, Any]:
    """Call Gardener graph for enrichment.
    
    Тепер викликає Commerce через Router, а не локально.
    """
    logger.info(f"[Gardener] Processing {len(product_ids)} products")
    
    # Виклик Commerce через Router
    from contextrouter import RouterClient
    
    router_client = RouterClient(
        endpoint="router.contextunity.ts.net:50051",
        mode="grpc",
    )
    
    # Використання Commerce тулза через Dispatcher Graph
    result = await router_client.invoke_dispatcher(
        messages=[{
            "role": "user",
            "content": f"Enrich products {product_ids} for tenant {tenant_id}",
        }],
        session_id=f"gardener-{tenant_id}",
        platform="commerce",
        allowed_tools=["enrich_products"],  # Тільки Commerce тулз
    )
    
    # Парсинг результату
    return {
        "results": result.get("enrichment_results", {}),
        "errors": result.get("errors", {}),
    }
```

## Інтеграція з Router

### Router знаходить Commerce тулзи

```python
# contextrouter/modules/tools/service_discovery.py

async def discover_all_service_tools():
    """Discover tools from all registered services."""
    
    services = [
        "shield.contextunity.ts.net:50052",
        "zero.contextunity.ts.net:50053",
        "worker.contextunity.ts.net:50054",
        "commerce.contextunity.ts.net:50055",  # Commerce
    ]
    
    # ... discovery logic ...
```

## Docker Compose для Commerce

```yaml
# contextcommerce/docker-compose.yml

version: '3.8'

services:
  commerce:
    build:
      context: .
      dockerfile: Dockerfile
    environment:
      - DATABASE_URL=postgresql://...
      - COMMERCE_GRPC_PORT=50055
      - TAILSCALE_HOSTNAME=commerce.contextunity.ts.net
    ports:
      - "50055:50055"  # gRPC
      - "8000:8000"    # Django Admin
    volumes:
      - ./:/app
    networks:
      - contextunity
```

## k8s Deployment для Commerce

```yaml
# k8s/deployments/commerce.yaml

apiVersion: apps/v1
kind: Deployment
metadata:
  name: contextcommerce
  namespace: contextunity-prod
spec:
  replicas: 3
  template:
    spec:
      containers:
      - name: commerce
        image: contextunity/commerce:v1.0.0
        env:
        - name: DATABASE_URL
          valueFrom:
            secretKeyRef:
              name: commerce-db
              key: url
        - name: COMMERCE_GRPC_PORT
          value: "50055"
        - name: TAILSCALE_HOSTNAME
          value: "commerce.contextunity.ts.net"
        ports:
        - containerPort: 50055
          name: grpc
        - containerPort: 8000
          name: http
---
apiVersion: v1
kind: Service
metadata:
  name: contextcommerce
  namespace: contextunity-prod
spec:
  selector:
    app: contextcommerce
  ports:
  - port: 50055
    targetPort: 50055
    name: grpc
  - port: 8000
    targetPort: 8000
    name: http
  type: ClusterIP
```

## Pulumi деплой Commerce

```python
# contextworkshop/cicd/proxmox-k8s/modules/infrastructure.py

def deploy_contextcommerce(
    k8s_provider,
    tailscale_config,
    environment: str,
    version: str,
):
    """Деплой ContextCommerce як окремого сервісу."""
    
    image_tag = "dev-latest" if environment == "dev" else version
    
    deployment = k8s.apps.v1.Deployment(
        f"contextcommerce-{environment}",
        metadata={
            "namespace": f"contextunity-{environment}",
            "name": "contextcommerce",
        },
        spec={
            "replicas": 3 if environment == "prod" else 1,
            "template": {
                "spec": {
                    "containers": [{
                        "name": "commerce",
                        "image": f"contextunity/commerce:{image_tag}",
                        "env": [
                            {"name": "ENVIRONMENT", "value": environment},
                            {"name": "COMMERCE_VERSION", "value": version},
                            {"name": "COMMERCE_GRPC_PORT", "value": "50055"},
                            {"name": "TAILSCALE_HOSTNAME", 
                             "value": f"commerce-{environment}.contextunity.ts.net"},
                        ],
                    }],
                },
            },
        },
        opts=pulumi.ResourceOptions(provider=k8s_provider),
    )
    
    return deployment
```

## Підключення інших проектів

### NSZU Report Analyst

**Поточна ситуація:**
- Використовує Router як бібліотеку
- Локальний граф для SQL аналізу

**Нова архітектура:**
```python
# projects/nszu_report_analyst/src/nszu/router_client.py

from contextrouter import RouterClient

router_client = RouterClient(
    endpoint="router.contextunity.ts.net:50051",  # Tailscale
    mode="grpc",
)

async def analyze_report(query: str):
    """Analyze report via Router."""
    result = await router_client.invoke_dispatcher(
        messages=[{"role": "user", "content": query}],
        session_id="nszu_session",
        platform="nszu",
    )
    return result
```

### PinkPony

**Поточна ситуація:**
- Використовує Router як бібліотеку
- Локальний news_engine граф

**Нова архітектура:**
```python
# projects/pinkpony/src/pinkpony/core/router.py

from contextrouter import RouterClient

router_client = RouterClient(
    endpoint="router.contextunity.ts.net:50051",  # Tailscale
    mode="grpc",
)

async def harvest_news(tenant_id: str):
    """Harvest news via Router."""
    result = await router_client.invoke_dispatcher(
        messages=[{
            "role": "user",
            "content": f"Harvest news for {tenant_id}",
        }],
        session_id=f"pinkpony-{tenant_id}",
        platform="pinkpony",
        allowed_tools=["news_harvest"],  # Тільки news tools
    )
    return result
```

### Інші проекти

**Command-PM, Ethical Stylist, Second Brain, Values in Action:**
- Всі підключаються до Router через Tailscale
- Router автоматично знаходить всі доступні тулзи
- Кожен проект має свій `tenant_id` для ізоляції

## Підсумок перебудови

### Що змінюється:

1. **ContextCommerce**:
   - Стає окремим мікросервісом з gRPC API
   - Публікує тулзи через ToolRegistryService
   - Доступний через Tailscale: `commerce.contextunity.ts.net:50055`

2. **Traverse**:
   - Підключається до Commerce через Tailscale
   - Використовує CommerceClient для викликів
   - Не залежить від локального імпорту

3. **Router**:
   - Автоматично знаходить Commerce тулзи при старті
   - Dispatcher Graph використовує Commerce тулзи
   - Не залежить від локального імпорту Commerce

4. **Інші проекти**:
   - Всі підключаються до Router через Tailscale
   - Router автоматично використовує всі доступні тулзи
   - Кожен проект має свій `tenant_id`

### Переваги нової архітектури:

- ✅ Чітке розділення сервісів
- ✅ Масштабованість (кожен сервіс окремо)
- ✅ Автоматична реєстрація тулзів
- ✅ Ізоляція через Tailscale
- ✅ Версіонування сервісів окремо
