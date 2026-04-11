# ContextView — Full Documentation

**Observability Dashboard for ContextUnity** — admin UI, agent management, trace inspection, memory browsing, and Langfuse cross-referencing.

---

## Overview

Primary responsibilities:

1. **Dashboard UI** — Django-based admin interface with traces, memory, agents, events
2. **Agent Management** — CRUD for agent configurations, permissions, tool policies
3. **Trace Observability** — search/browse traces, step details, Langfuse cross-referencing
4. **Memory Browsing** — inspect episodic and entity memory across tenants
5. **gRPC AdminService** — 11 RPCs for programmatic admin access
6. **MCP Server** — 7 FastMCP tools for AI-driven admin queries
7. **Healing & Analytics** — error detection, service recovery, system analytics

---

## Architecture

```
src/
├── contextunity/             ← Main Django app
│   ├── service/
│   │   ├── admin_service.py  ← gRPC AdminService (18 RPCs)
│   │   ├── interceptors.py   ← ViewPermissionInterceptor (admin:read/write)
│   │   └── server.py         ← gRPC server setup
│   │
│   ├── api/
│   │   └── admin_client.py   ← AdminClient SDK (gRPC wrapper)
│   │
│   ├── mcp/
│   │   └── server.py         ← FastMCP tools server (7 tools)
│   │
│   ├── data/
│   │   └── brain_client.py   ← BrainDataClient (Brain reads with Redis cache)
│   │
│   ├── models.py             ← Agent model (Django ORM)
│   │
│   ├── monitoring/
│   │   └── notification_handler.py ← Notification logic
│   │
│   ├── analytics/
│   │   ├── analytics_agent.py ← System analytics aggregation
│   │   └── error_detector.py  ← Error pattern detection
│   │
│   ├── healing/
│   │   ├── service_healer.py  ← Automated service recovery
│   │   └── code_fixer.py      ← Code fix suggestions
│   │
│   └── management/commands/
│       └── seed_agents.py     ← Seed default agent configs
│
├── dashboard/                 ← Django dashboard views
│   ├── urls.py                ← Dashboard URL routing
│   └── views/
│       ├── index.py           ← Dashboard homepage
│       ├── traces.py          ← Trace list and detail views
│       ├── agents.py          ← Agent management views
│       ├── memory.py          ← Memory browsing views
│       ├── events.py          ← Event log views
│       └── charts.py          ← Chart data endpoints
│
└── templates/
    ├── base.html              ← Base layout
    ├── dashboard/
    │   ├── index.html         ← Dashboard homepage
    │   ├── traces.html        ← Trace list
    │   ├── trace_detail.html  ← Trace detail with panels
    │   ├── agents.html        ← Agent list
    │   ├── agent_detail.html  ← Agent config detail
    │   ├── agent_hierarchy.html ← Agent permissions tree
    │   ├── memory.html        ← Memory browser
    │   ├── memory_events.html ← Memory event log
    │   ├── events.html        ← System events
    │   ├── event_detail.html  ← Event detail
    │   └── includes/          ← Trace detail partials
    │       ├── _trace_journey.html
    │       ├── _trace_kpi.html
    │       ├── _trace_memory.html
    │       ├── _trace_panels.html
    │       ├── _trace_modals.html
    │       └── _trace_scripts.html
    └── includes/
        ├── _design_tokens.html
        └── _design_components.html
```

---

## Agent Model

Agent configurations stored in contextunity.view's Django DB:

```python
class Agent(models.Model):
    agent_id = CharField(unique=True)      # "rag-agent", "gardener"
    agent_name = CharField()               # Human label
    service = CharField()                  # "router", "worker", "commerce"
    agent_type = CharField()               # "dispatcher", "gardener", "matcher"
    status = CharField(choices=AgentStatus) # active/paused/error/offline

    # Permissions
    permissions = JSONField(default=list)  # ["brain:read", "graph:rag"]
    allowed_tools = JSONField(default=list)
    denied_tools = JSONField(default=list)

    # Multi-tenant
    tenant_id = CharField(null=True)

    # Config
    config = JSONField(default=dict)       # {"profile": "rag_full", ...}
```

---

## Security & Access Control

All Admin RPCs are protected by `ViewPermissionInterceptor`:

```python
# interceptors.py
RPC_PERMISSION_MAP = {
    "ListAgents": "admin:read",
    "GetAgentConfig": "admin:read",
    "UpdateAgentPermissions": "admin:write",
    "UpdateAgentTools": "admin:write",
    # ... 18 total RPCs
}
```

Two-layer enforcement:
1. **Interceptor** — `ViewPermissionInterceptor` verifies RPC-level permission, creates `VerifiedAuthContext`
2. **Handler** — `_require_admin()` calls `authorize()` for defense-in-depth

Read operations require `admin:read`. Write operations (UpdateAgentPermissions, UpdateAgentTools, TriggerSelfHealing, DetectSystemErrors) require `admin:write`.

---

## AdminService gRPC (18 RPCs)

| RPC | Category | Permission | Description |
|-----|----------|-----------|-------------|
| `ListAgents` | Agents | admin:read | List agents with permissions |
| `GetAgentConfig` | Agents | admin:read | Get agent config by ID |
| `UpdateAgentPermissions` | Agents | admin:write | Update agent permission list |
| `UpdateAgentTools` | Agents | admin:write | Update allowed/denied tools |
| `GetAgentActivity` | Agents | admin:read | Activity log (last N hours) |
| `GetTraceDetails` | Traces | admin:read | Full trace from Brain |
| `SearchTraces` | Traces | admin:read | Search by service/agent/status |
| `GetTraceChainOfThought` | Traces | admin:read | CoT reasoning chain |
| `GetTraceLangfuse` | Traces | admin:read | Langfuse URL cross-reference |
| `GetMemoryStats` | Memory | admin:read | Real counts from Brain |
| `GetMemoryLayerStats` | Memory | admin:read | Per-layer stats |
| `BrowseMemory` | Memory | admin:read | Browse episodic/entity memory |
| `GetServiceHealth` | Health | admin:read | Health of all services |
| `GetServiceMetrics` | Health | admin:read | Service metrics |
| `CheckServiceConnectivity` | Health | admin:read | Connectivity check |
| `GetSystemAnalytics` | Analytics | admin:read | System analytics |
| `GetErrorAnalytics` | Analytics | admin:read | Error analytics |
| `DetectSystemErrors` | Healing | admin:write | Detect error patterns |
| `TriggerSelfHealing` | Healing | admin:write | Trigger recovery |
| `GetHealingStatus` | Healing | admin:read | Recovery status |

---

## MCP Tools (7 tools)

| Tool | Tags | Description |
|------|------|-------------|
| `get_recent_traces` | traces, query | Get recent agent execution traces |
| `get_trace_stats` | traces, query | Trace statistics per tenant |
| `get_episode_stats` | memory, query | Episode/memory statistics |
| `get_recent_episodes` | memory, query | Recent memory episodes |
| `list_agents` | agents, query | List all agent configurations |
| `get_agent_detail` | agents, query | Get agent config by ID |
| `brain_search` | search, query | Semantic search in Brain |

### Running MCP Server

```bash
# stdio mode (for Cursor/Claude Desktop)
uv run python -m contextunity.mcp.server

# SSE mode (for web clients)
uv run python -m contextunity.mcp.server --sse --port 8101
```

---

## Dashboard UI

Django-based web interface at `http://localhost:8000/dashboard/`:

- **Homepage** — Overview with key metrics
- **Traces** — Browse and search agent execution traces. Features a recently overhauled UI for hierarchical tracing (nested steps), precise tracking of LLM usage and execution costs (integrating contextunity.router's AutoTracer output), KPI panels, memory usage, and Langfuse links
- **Agents** — View and manage agent configurations, permissions, tool policies
- **Memory** — Browse episodic and entity memory across tenants
- **Events** — System event log with detail views

Templates use partial includes for modularity (e.g. `_trace_journey.html`, `_trace_kpi.html`, `_trace_panels.html`), natively rendering the full depth of LLM metadata and timing context generated by Router.

---

## Data Flow

```
┌──────────┐     gRPC      ┌──────────────┐     gRPC     ┌────────────┐
│ MCP Tool │ ──────────────▶│ AdminService │ ─────────────▶│   Brain    │
│ (FastMCP)│                │  (Django DB  │               │ (Postgres) │
│          │◀──────────────│   + Brain)   │◀─────────────│            │
└──────────┘  ContextUnit   └──────────────┘  ContextUnit  └────────────┘

┌──────────┐     HTTP       ┌──────────────┐
│ Browser  │ ──────────────▶│  Dashboard   │ (same data sources)
│          │◀──────────────│   (Django)   │
└──────────┘                └──────────────┘
```

- Agent configs → Django DB (local to View)
- Traces, episodes, facts → Brain via `BrainDataClient`
- Health checks → direct gRPC to each service
- Langfuse URLs → constructed from `LANGFUSE_HOST`, `LANGFUSE_PROJECT_ID`

---

## Key Files Reference

| File | Lines | Purpose |
|------|-------|---------|
| `service/admin_service.py` | ~700 | AdminService gRPC (18 RPCs) |
| `service/interceptors.py` | ~75 | ViewPermissionInterceptor (admin:read/write) |
| `service/server.py` | ~80 | gRPC server setup |
| `api/admin_client.py` | ~400 | AdminClient SDK |
| `mcp/server.py` | ~335 | FastMCP tools server (7 tools) |
| `data/brain_client.py` | ~180 | Brain data reader with Redis cache |
| `models.py` | ~90 | Agent Django model |
| `healing/service_healer.py` | ~140 | Service recovery logic |
| `analytics/analytics_agent.py` | ~150 | System analytics |
| `analytics/error_detector.py` | ~120 | Error pattern detection |

---

*Last updated: March 2026*


---
