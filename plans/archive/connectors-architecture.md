# External API Connectors Architecture

## Overview

ContextCommerce needs to integrate with external e-commerce platforms (Horoshop, etc.). This plan defines a **Connectors** module — a registry of typed API clients that abstract external platform differences.

## Architecture

```
contextcommerce/src/connectors/
├── __init__.py           # Registry
├── base.py               # BaseConnector (Pydantic)
├── horoshop/             # Horoshop connector (registered from Traverse)
│   ├── __init__.py
│   ├── client.py         # HoroshopClient
│   ├── models.py         # Pydantic models
│   └── mapping.py        # Oscar ↔ Horoshop mappers
└── registry.py           # ConnectorRegistry
```

## Design Principles

1. **Pydantic Models** — All request/response types are Pydantic
2. **httpx async** — Modern async HTTP client
3. **Retry + Backoff** — Built-in resilience
4. **Typed** — Full type hints, mypy clean
5. **Testable** — HTTPx mocking, no global state

## Base Connector Contract

```python
from abc import ABC, abstractmethod
from pydantic import BaseModel
from typing import TypeVar, Generic

T = TypeVar("T", bound=BaseModel)

class BaseConnector(ABC, Generic[T]):
    """Base class for external API connectors."""
    
    name: str  # e.g., "horoshop"
    
    @abstractmethod
    async def health_check(self) -> bool:
        """Check if the external API is reachable."""
        ...
    
    @abstractmethod
    async def sync_products(self, products: list[T]) -> SyncResult:
        """Push products to external platform."""
        ...
    
    @abstractmethod
    async def fetch_orders(self, since: datetime) -> list[Order]:
        """Pull orders from external platform."""
        ...
```

## Connector Registry

```python
from typing import Type

class ConnectorRegistry:
    """Registry of available connectors."""
    
    _connectors: dict[str, Type[BaseConnector]] = {}
    
    @classmethod
    def register(cls, name: str):
        """Decorator to register a connector."""
        def decorator(connector_cls: Type[BaseConnector]):
            cls._connectors[name] = connector_cls
            return connector_cls
        return decorator
    
    @classmethod
    def get(cls, name: str) -> Type[BaseConnector]:
        """Get a connector by name."""
        if name not in cls._connectors:
            raise ValueError(f"Connector '{name}' not registered")
        return cls._connectors[name]
```

## Horoshop Integration

The Horoshop connector is **registered from Traverse project**, not in Commerce core:

```python
# projects/traverse/connectors/horoshop.py

from contextcommerce.connectors import ConnectorRegistry, BaseConnector
from .models import HoroshopProduct, HoroshopOrder

@ConnectorRegistry.register("horoshop")
class HoroshopConnector(BaseConnector[HoroshopProduct]):
    """Horoshop API connector for Traverse."""
    
    name = "horoshop"
    
    def __init__(self, config: HoroshopConfig):
        self.client = HoroshopClient(
            base_url=config.api_url,
            api_key=config.api_key,
        )
    
    async def sync_products(self, products: list[HoroshopProduct]) -> SyncResult:
        # Implementation
        ...
```

## Configuration

Connector configuration comes from environment or Django settings:

```python
# contextcommerce/settings.py

CONNECTORS = {
    "horoshop": {
        "api_url": env("HOROSHOP_API_URL"),
        "api_key": env("HOROSHOP_API_KEY"),
        "store_id": env("HOROSHOP_STORE_ID"),
    },
}
```

## Usage Example

```python
# In a service or management command

from contextcommerce.connectors import ConnectorRegistry

async def sync_to_storefront(products: list[DealerProduct]):
    connector = ConnectorRegistry.get("horoshop")(config)
    
    mapped = [map_to_horoshop(p) for p in products]
    result = await connector.sync_products(mapped)
    
    logger.info(f"Synced {result.success_count} products")
```

## Implementation Steps

### Phase 1: Foundation
- [ ] Create `connectors/` module structure
- [ ] Define `BaseConnector` abstract class
- [ ] Implement `ConnectorRegistry`
- [ ] Add configuration loading

### Phase 2: Horoshop Connector
- [ ] Implement `HoroshopClient` (httpx async)
- [ ] Define Pydantic models for Horoshop API
- [ ] Create Oscar ↔ Horoshop mappers
- [ ] Register from Traverse project

### Phase 3: Oscar Integration
- [ ] Create `SyncService` for orchestration
- [ ] Add Django management command for manual sync
- [ ] Integrate with Harvester pipeline (post-enrichment)

### Phase 4: Testing
- [ ] Unit tests with httpx mocking
- [ ] Integration tests with Horoshop sandbox
- [ ] E2E test with real products

## Files Reference

| Path | Purpose |
|------|---------|
| `contextcommerce/src/connectors/base.py` | Abstract connector |
| `contextcommerce/src/connectors/registry.py` | Registry class |
| `projects/traverse/connectors/horoshop.py` | Horoshop impl |
| `projects/traverse/connectors/models.py` | Horoshop Pydantic models |

## Related Plans

- `site-integration-horoshop.md` — Horoshop-specific details
- `canonical-product-model.md` — Oscar product structure
- `product-enrichment-pipeline.md` — Pre-sync enrichment

## ContextUnity Integration

Connectors enable Commerce to sync with external platforms while keeping the core Oscar-agnostic:

```
ContextCommerce (PIM)
       │
       ▼
┌──────────────────┐
│ Connector Module │  ← Registered from Traverse
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│ Horoshop API     │  ← External storefront
└──────────────────┘
```

**CONTEXT UNITY — Unified Commerce!**
