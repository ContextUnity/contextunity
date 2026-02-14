# REST Gateway + Redis Persistence for External Projects

**Status**: Draft  
**Priority**: High  
**Created**: 2026-02-14

## Problem

External projects (NSZU/ContextMed) currently need `contextcore` Python package 
to communicate with Router via gRPC. This creates an unnecessary coupling:

- Projects must install ContextUnity packages
- Projects must stay in sync with proto changes
- Projects need Python gRPC tooling

Additionally, project registrations are **lost on Router restart** because 
tools/graphs are stored only in memory (`_tool_registry`, `graph_registry`).

## Solution

### Phase 1: REST API Gateway (Router side)

Add a lightweight HTTP API alongside the existing gRPC server. 
Projects use plain `requests.post()` — zero ContextUnity dependencies.

#### Endpoints

```
POST /v1/projects/register
POST /v1/dispatch
POST /v1/projects/{project_id}/deregister
GET  /v1/projects/{project_id}/status
GET  /v1/health
```

#### Implementation

**File**: `contextrouter/service/rest_gateway.py`

```python
from aiohttp import web

async def register_project(request: web.Request) -> web.Response:
    """POST /v1/projects/register
    
    Body (JSON):
    {
        "project_id": "contextmed",
        "tools": [{
            "name": "execute_medical_sql",
            "type": "sql",
            "description": "...",
            "config": {
                "database_url": "postgresql://...",
                "schema_description": "...",
                "read_only": true,
                "max_rows": 500,
                "statement_timeout_ms": 5000
            }
        }],
        "graph": {
            "name": "contextmed",
            "template": "sql_analytics",
            "config": {
                "planner_prompt": "...",
                "tool_bindings": ["execute_medical_sql"],
                "max_retries": 2
            }
        }
    }
    
    Response:
    {
        "status": "ok",
        "registered_tools": ["execute_medical_sql", "execute_medical_sql_validate"],
        "graph": "contextmed"
    }
    """

async def dispatch(request: web.Request) -> web.Response:
    """POST /v1/dispatch
    
    Body (JSON):
    {
        "tenant_id": "contextmed",
        "messages": [
            {"role": "user", "content": "Покажи статистику відмов"}
        ],
        "allowed_tools": ["execute_medical_sql"]
    }
    
    Response:
    {
        "messages": [
            {"role": "assistant", "content": "..."}
        ],
        "usage": {"input_tokens": 1234, "output_tokens": 567}
    }
    """

async def deregister_project(request: web.Request) -> web.Response:
    """POST /v1/projects/{project_id}/deregister"""

async def project_status(request: web.Request) -> web.Response:
    """GET /v1/projects/{project_id}/status
    
    Response:
    {
        "project_id": "contextmed",
        "registered": true,
        "tools": ["execute_medical_sql", "execute_medical_sql_validate"],
        "graph": "contextmed",
        "registered_at": "2026-02-14T14:06:39Z"
    }
    """

async def health(request: web.Request) -> web.Response:
    """GET /v1/health"""
```

#### Server integration

**File**: `contextrouter/service/server.py` — start aiohttp alongside gRPC:

```python
async def serve():
    # ... existing gRPC setup ...
    
    # Start REST gateway on separate port
    rest_port = int(os.getenv("ROUTER_REST_PORT", "8080"))
    rest_app = create_rest_app(dispatcher)
    runner = web.AppRunner(rest_app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", rest_port)
    await site.start()
    logger.info("REST gateway started on :%d", rest_port)
```

### Phase 2: Redis Persistence for Registrations

Store project registration data in Redis so projects survive Router restarts.

#### Redis Key Schema

```
router:projects:{project_id}        → JSON blob with full registration payload
router:projects:{project_id}:tools  → SET of registered tool names
router:projects:{project_id}:meta   → HASH {registered_at, graph_name, template}
router:projects:index                → SET of all registered project_ids
```

#### Implementation

**File**: `contextrouter/service/project_store.py`

```python
"""Persistent project registration store backed by Redis."""

import json
from contextrouter.modules.providers.redis import RedisProvider

KEY_PREFIX = "router:projects"

class ProjectStore:
    """Store/restore project registrations in Redis."""
    
    def __init__(self, redis: RedisProvider):
        self._redis = redis
    
    async def save_registration(self, project_id: str, payload: dict) -> None:
        """Save full registration payload for project."""
        key = f"{KEY_PREFIX}:{project_id}"
        await self._redis.set(key, json.dumps(payload))
        await self._redis.sadd(f"{KEY_PREFIX}:index", project_id)
    
    async def remove_registration(self, project_id: str) -> None:
        """Remove project registration."""
        await self._redis.delete(f"{KEY_PREFIX}:{project_id}")
        await self._redis.srem(f"{KEY_PREFIX}:index", project_id)
    
    async def get_registration(self, project_id: str) -> dict | None:
        """Get project registration payload."""
        data = await self._redis.get(f"{KEY_PREFIX}:{project_id}")
        return json.loads(data) if data else None
    
    async def list_projects(self) -> list[str]:
        """List all registered project IDs."""
        return list(await self._redis.smembers(f"{KEY_PREFIX}:index"))
    
    async def restore_all(self) -> list[str]:
        """Restore all project registrations on startup.
        
        Called during Router boot. For each saved project:
        1. Load registration payload
        2. Create tools via tool_factory
        3. Register graph
        
        Returns list of restored project IDs.
        """
        projects = await self.list_projects()
        restored = []
        for pid in projects:
            payload = await self.get_registration(pid)
            if payload:
                # Re-run registration logic
                # (same as RegisterTools handler but from saved data)
                restored.append(pid)
        return restored
```

#### Startup flow

```python
# In server.py serve():
async def serve():
    # ... existing setup ...
    
    # Restore project registrations from Redis
    store = ProjectStore(redis_provider)
    restored = await store.restore_all()
    if restored:
        logger.info("Restored %d projects from Redis: %s", len(restored), restored)
```

#### Registration handler update

```python
# In dispatcher_service.py RegisterTools:
async def RegisterTools(self, request, context):
    # ... existing logic (create tools, register graph) ...
    
    # Persist to Redis
    await self._project_store.save_registration(
        project_id=params.project_id,
        payload=unit.payload,  # Save the raw payload for restore
    )
```

### Phase 3: Update NSZU Client (Project side)

Replace all gRPC code with simple HTTP calls.

**File**: `nszu/src/chat/apps.py`

```python
def _register_with_router(self):
    """Register with Router via REST API."""
    import requests
    
    router_url = os.environ.get("CONTEXTROUTER_URL", "http://localhost:8080")
    database_url = os.environ.get("DATABASE_URL", "")
    
    response = requests.post(f"{router_url}/v1/projects/register", json={
        "project_id": "contextmed",
        "tools": [{
            "name": "execute_medical_sql",
            "type": "sql",
            "description": "Execute medical SQL query",
            "config": {
                "database_url": database_url,
                "schema_description": DB_SCHEMA,
                "read_only": True,
                "max_rows": 500,
            }
        }],
        "graph": {
            "name": "contextmed",
            "template": "sql_analytics",
            "config": {"planner_prompt": SYSTEM_PROMPT}
        }
    })
    response.raise_for_status()
    logger.info("✅ Registered: %s", response.json())
```

**File**: `nszu/src/chat/views.py`

```python
def _call_router(messages):
    """Call Router via REST API."""
    import requests
    
    router_url = os.environ.get("CONTEXTROUTER_URL", "http://localhost:8080")
    
    response = requests.post(f"{router_url}/v1/dispatch", json={
        "tenant_id": "contextmed",
        "messages": messages,
    }, timeout=60)
    response.raise_for_status()
    return response.json().get("messages", [])
```

**File**: `nszu/pyproject.toml` — remove `contextcore` dependency entirely:

```toml
# No more [ai] optional dependency needed!
# Just standard requests (already in Django ecosystem)
```

## Execution Order

| # | Phase | Scope | Effort |
|---|-------|-------|--------|
| 1 | REST Gateway | Router | ~2h |
| 2 | Redis Persistence | Router | ~1.5h |
| 3 | Update NSZU Client | NSZU | ~30min |

## Security Notes

- REST gateway should validate `Authorization: Bearer <token>` header
- `database_url` in registration payload is sensitive → store encrypted in Redis
- Rate-limit registration endpoints (max 10 req/min per IP)
- Dispatch endpoint uses same security scopes as gRPC ExecuteDispatcher

## Config

```bash
# Router .env
ROUTER_REST_PORT=8080          # REST gateway port (default: 8080)
ROUTER_REST_ENABLED=true       # Enable REST gateway
ROUTER_PERSIST_PROJECTS=true   # Persist registrations in Redis

# NSZU .env (simplified!)
CONTEXTROUTER_URL=http://localhost:8080   # Just HTTP, no gRPC
DATABASE_URL=postgresql://...             # Same DB for Django and Router tool
```

## Dependencies

Router: `aiohttp` (already available via `langchain` transitive dep, or add explicitly)

NSZU: `requests` (already in Django ecosystem) — **zero new dependencies**

## Key Benefits

1. **Zero coupling**: NSZU needs no ContextUnity packages
2. **Survive restarts**: Redis persistence means registrations persist
3. **Simple onboarding**: Any language/framework can `POST` JSON
4. **Backward compatible**: gRPC still works for internal services
