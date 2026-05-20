# View Service Architecture

ContextView is the observability dashboard, management interface, and FastMCP server for the ContextUnity monorepo.

---

## Directory Layout

```
services/view/src/contextunity/view/
├── service/
│   ├── admin_service.py     # AdminService gRPC (18+ RPCs)
│   ├── server.py            # gRPC server setup
│   └── interceptors.py      # ViewPermissionInterceptor (admin:read/write)
├── api/
│   ├── admin_client.py      # AdminClient SDK (Python client)
│   └── admin_token.py       # Admin token management
├── mcp/
│   └── server.py            # FastMCP tool server (20+ tools / 7 diagnostic tools)
├── data/
│   ├── brain_client.py      # BrainDataClient (gRPC → Brain reader with Redis cache)
│   ├── multi_brain_client.py # Multi-tenant Brain client
│   ├── aggregations.py      # Data aggregation helpers
│   ├── async_helpers.py     # Async utilities
│   └── brain_db/            # Database query helpers
│       ├── agents.py        # Agent queries
│       ├── analytics.py     # Analytics queries
│       ├── episodes.py      # Episode queries
│       ├── knowledge.py     # Knowledge queries
│       ├── traces.py        # Trace queries
│       ├── schemas.py       # Query schemas
│       └── helpers.py       # DB helpers
├── dashboard/               # Django template views
│   ├── apps.py              # Dashboard app config
│   ├── urls.py              # URL routing
│   ├── templatetags/
│   │   └── brain_filters.py # Custom template filters
│   └── views/
│       ├── index.py         # Dashboard homepage
│       ├── agents.py        # Agent management views
│       ├── charts.py        # Chart data endpoints
│       ├── events.py        # Event log views
│       ├── memory.py        # Memory browsing views
│       └── traces/
│           ├── search.py    # Trace search/list
│           └── detail.py    # Trace detail view
├── models.py                # Agent model (Django ORM)
├── admin.py                 # Django admin registration
├── tasks.py                 # Background tasks
├── monitoring/              # Health check aggregation
├── analytics/               # System analytics engine
│   ├── analytics_agent.py   # Analytics aggregation
│   └── error_detector.py    # Error pattern detection
├── healing/                 # Self-healing
│   ├── service_healer.py    # Automated service recovery
│   └── code_fixer.py        # Code fix suggestions
└── migrations/              # Django migrations
```

---

## Agent Configuration Model

Agent configurations and tools permissions are stored inside ContextView's Django database:

```python
from django.db import models

class Agent(models.Model):
    agent_id = models.CharField(max_length=100, unique=True)
    agent_name = models.CharField(max_length=100)
    service = models.CharField(max_length=100)
    agent_type = models.CharField(max_length=50)
    status = models.CharField(max_length=20, default="active")
    permissions = models.JSONField(default=list)     # Permitted actions list
    allowed_tools = models.JSONField(default=list)   # Allowed tools whitelist
    denied_tools = models.JSONField(default=list)    # Denied tools blacklist
    config = models.JSONField(default=dict)          # LLM config / parameters
    tenant_id = models.CharField(max_length=100)
```

### Router Config Cache
On startup and periodically during execution, ContextRouter fetches agent definitions from the `AdminService` gRPC interface of ContextView. This definition is cached in `AgentConfigCache` with a 5-minute TTL to reduce RPC lookup overhead.

---

## Integration Connections

* **ContextBrain**: `BrainDataClient` queries execution traces, episodic memories, and facts from the central postgres instance, wrapping it in a Redis cache.
* **ContextRouter**: Pulls Agent configurations and pushes tool registration updates.
* **Langfuse Observatory**: Tracks trace IDs to cross-reference executions with the external Langfuse metrics dashboard.
* **Ecosystem Health Checks**: View aggregates health status by calling the gRPC health endpoints of all running microservices.

---

## gRPC AdminService RPCs

| Category | RPCs |
|----------|------|
| **Agents** | ListAgents, GetAgentConfig, UpdateAgentPermissions, UpdateAgentTools, GetAgentActivity |
| **Traces** | GetTraceDetails, SearchTraces, GetTraceChainOfThought, GetTraceLangfuse |
| **Memory** | GetMemoryStats, GetMemoryLayerStats, BrowseMemory |
| **Health** | GetServiceHealth, GetServiceMetrics, CheckServiceConnectivity |
| **Analytics** | GetSystemAnalytics, GetErrorAnalytics |
| **Healing** | DetectSystemErrors, TriggerSelfHealing, GetHealingStatus |

---

## MCP Tools (7 diagnostic tools)

| Tool | Description |
|------|-------------|
| `get_recent_traces` | Recent agent execution traces |
| `get_trace_stats` | Trace statistics per tenant |
| `get_episode_stats` | Episode/memory statistics |
| `get_recent_episodes` | Recent memory episodes |
| `list_agents` | List all agent configurations |
| `get_agent_detail` | Get agent config by ID |
| `brain_search` | Semantic search in Brain |

---

## Configuration Settings

ContextView reads settings from the environment:

| Variable | Description |
|----------|-------------|
| `DJANGO_SETTINGS_MODULE` | Django settings path (e.g. `config.settings`) |
| `CU_BRAIN_GRPC_URL` | gRPC address for the Brain service (defaults to `localhost:50051`) |
| `LANGFUSE_HOST` | Langfuse instance URL |
| `LANGFUSE_PROJECT_ID` | Langfuse project ID |

---

## Golden Paths & Runbooks

### 1. Adding a Dashboard View
1. Create view in `dashboard/views/myview.py`.
2. Add URL pattern in `dashboard/urls.py`.
3. Create template in `templates/dashboard/myview.html`.
4. Use template includes for modularity (partial `_*.html` files).
5. **Django templates only** — do not use React/Vue.

### 2. Adding an AdminService RPC
1. Add to `admin.proto` in `packages/core/protos/` (append-only).
2. Run `uv run python scripts/build_protos.py`.
3. Implement handler in `service/admin_service.py`.
4. Add permission to `RPC_PERMISSION_MAP` in `service/interceptors.py`.
5. Add `_require_admin()` call in handler for defense-in-depth.

### 3. Adding an MCP Tool
1. Add tool function in `mcp/server.py` with `@mcp.tool()` decorator.
2. Use `BrainDataClient` or Django ORM for data access.
3. Return structured data (dicts/lists).

### 4. Seeding Agent Configs
To seed default agent configurations into View's database:
```bash
uv run python manage.py seed_agents
```

---

## Strict Boundaries & Dashboard Invariants
1. **Django Templates Only**: All dashboard frontends MUST use standard Django server-side template rendering with partial component includes. Heavy client-side JavaScript frameworks (React, Vue, etc.) are strictly FORBIDDEN.
2. **Telemetry and Trace Isolation**: View retrieves trace telemetry, agent episodes, and memory facts exclusively by querying ContextBrain via `BrainDataClient` (gRPC). It must not query Brain's database directly.
3. **Admin Verification & Auth**: All observability RPCs and routes require `admin:read` or `admin:write` token scopes. Mutations (e.g. updating agent permissions, triggering self-healing) require double-check verification (`_require_admin()` helper).
4. **Agent Configurations**: Agent configurations are persisted in View's local Django database. Real-time run runtimes are resolved dynamically.
