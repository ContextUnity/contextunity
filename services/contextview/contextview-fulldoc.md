# ContextView — Full Documentation

**Control Plane and Dashboard Layer of ContextUnity**

ContextView provides operator-facing admin UI, MCP tools, and gRPC services for ContextUnity. It aggregates service health, agent management, memory browsing, and trace observability through stable service contracts.

---

## Overview

Primary responsibilities:

1. **Agent Management** — CRUD for agent configurations, permissions, tool policies
2. **Trace Observability** — search/browse traces, Langfuse cross-referencing
3. **Memory Browsing** — inspect episodic and entity memory across tenants
4. **Service Health** — aggregated health checks, connectivity tests
5. **MCP Server** — FastMCP-based tool server for AI-driven admin
6. **Self-Healing** — error detection and automated service recovery

---

## Architecture

```
src/contextunity/
├── service/
│   ├── admin_service.py   ← gRPC AdminService (14 RPCs)
│   └── server.py          ← gRPC server setup
│
├── api/
│   └── admin_client.py    ← AdminClient SDK (gRPC)
│
├── mcp/
│   └── server.py          ← FastMCP tools (20+ tools)
│
├── data/
│   └── brain_client.py    ← BrainDataClient (read from Brain)
│
├── models.py              ← Agent model (Django ORM)
│
├── monitoring/            ← Health check aggregation
├── analytics/             ← System analytics
└── healing/               ← Self-healing logic
```

---

## Agent Model

Agent configurations are stored in ContextView's Django DB (not Brain):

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

## AdminService RPCs

| RPC | Category | Description |
|-----|----------|-------------|
| `ListAgents` | Agents | List agents with permissions |
| `GetAgentConfig` | Agents | Get agent config by ID |
| `UpdateAgentPermissions` | Agents | Update agent permission list |
| `UpdateAgentTools` | Agents | Update allowed/denied tools |
| `GetAgentActivity` | Agents | Activity log (last N hours) |
| `GetTraceDetails` | Traces | Full trace from Brain |
| `SearchTraces` | Traces | Search by service/agent/status |
| `GetTraceLangfuse` | Traces | Langfuse URL cross-reference |
| `GetMemoryStats` | Memory | Real counts from Brain |
| `BrowseMemory` | Memory | Browse episodic/entity memory |
| `GetServiceHealth` | Health | Health of all services |
| `GetServiceMetrics` | Health | Detailed metrics per service |

---

## MCP Tools

ContextView exposes tools via FastMCP (stdio/SSE modes):

### Categories

| Category | Tools |
|----------|-------|
| **Health** | `get_service_health`, `get_service_metrics`, `check_service_connectivity` |
| **Memory** | `get_memory_stats`, `get_memory_layer_stats`, `get_memory_usage`, `browse_memory` |
| **Agents** | `list_agents`, `get_agent_config`, `update_agent_permissions`, `get_agent_activity` |
| **Traces** | `get_trace_details`, `search_traces`, `get_trace_chain_of_thought`, `get_trace_langfuse` |
| **Analytics** | `get_system_analytics`, `get_error_analytics`, `get_performance_analytics` |
| **Healing** | `detect_errors`, `heal_service`, `get_healing_status` |

### Running MCP Server

```bash
# stdio mode (for Cursor/Claude Desktop)
uv run python -m contextunity.mcp.server

# SSE mode (for web clients)
uv run python -m contextunity.mcp.server --sse --port 8101
```

---

## Data Flow

```
┌──────────┐     gRPC      ┌──────────────┐     gRPC     ┌────────────┐
│ MCP Tool │ ──────────────▶│ AdminService │ ─────────────▶│   Brain    │
│ (FastMCP)│                │  (Django DB  │               │ (Postgres) │
│          │◀──────────────│   + Brain)   │◀─────────────│            │
└──────────┘  ContextUnit   └──────────────┘  ContextUnit  └────────────┘
```

- Agent configs → Django DB (local to View)
- Traces, episodes, facts → Brain via `BrainDataClient`
- Health checks → direct gRPC to each service
- Langfuse URLs → constructed from env vars (`LANGFUSE_HOST`, `LANGFUSE_PROJECT_ID`)

---

## Integration Model

- ContextView consumes service data via gRPC contracts
- `BrainDataClient` wraps Brain gRPC with Redis caching for dashboard reads
- Cross-service integrations remain generic and project-agnostic
- Agent permission profiles are cached in Router (via `AgentConfigCache`)

---

## Key Files

| File | Purpose |
|------|---------|
| `service/admin_service.py` | AdminService gRPC (14 RPCs) |
| `service/server.py` | gRPC server setup |
| `api/admin_client.py` | AdminClient SDK |
| `mcp/server.py` | FastMCP tools server |
| `data/brain_client.py` | Brain data reader with Redis cache |
| `models.py` | Agent Django model |

---

## Documentation Policy

- `contextview-fulldoc.md` is the canonical in-repo service reference.
- Public docs belong to `docs/view/` when active.
- Project-specific behavior belongs under `cu-projects/<project>/`.

---

*Last updated: February 2026*
