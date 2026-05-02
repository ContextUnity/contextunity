---
name: contextunity-view-internals
description: Manage contextunity.view admin dashboard, MCP server, agent configs, and observability.
---

# View Operations Skill

Use this skill to manage the contextunity.view admin dashboard, MCP tools, agent configurations, and service observability.

## Architecture

```
services/view/src/contextunity/
├── service/
│   ├── admin_service.py     # AdminService gRPC (14 RPCs)
│   └── server.py            # gRPC server setup
├── api/
│   └── admin_client.py      # AdminClient SDK (Python client)
├── mcp/
│   └── server.py            # FastMCP tool server (20+ tools)
├── data/
│   └── brain_client.py      # BrainDataClient (Brain reader with Redis cache)
├── models.py                # Agent model (Django ORM)
├── admin.py                 # Django admin registration
├── tasks.py                 # Background tasks
├── monitoring/              # Health check aggregation
├── analytics/               # System analytics engine
└── healing/                 # Self-healing error recovery
```

## Running contextunity.view

```bash
cd services/view

# Django dev server
uv run python src/manage.py runserver

# MCP server (stdio mode — for Cursor/Claude Desktop)
uv run python -m contextunity.mcp.server

# MCP server (SSE mode — for web clients)
uv run python -m contextunity.mcp.server --sse --port 8101

# Run tests
uv run --package contextunity.view pytest
```

## AdminService RPCs

14 gRPC methods organized by category:

### Agent Management
- `ListAgents` — List agents with permissions and status
- `GetAgentConfig` — Get agent config by ID
- `UpdateAgentPermissions` — Update agent permission list
- `UpdateAgentTools` — Update allowed/denied tool lists
- `GetAgentActivity` — Activity log for last N hours

### Trace Observability
- `GetTraceDetails` — Full trace details from Brain
- `SearchTraces` — Search traces by service/agent/status/time
- `GetTraceLangfuse` — Langfuse URL cross-reference

### Memory Browsing
- `GetMemoryStats` — Real memory counts from Brain
- `BrowseMemory` — Browse episodic/entity memory across tenants

### Service Health
- `GetServiceHealth` — Aggregated health status
- `GetServiceMetrics` — Detailed metrics per service

## MCP Tools (20+)

FastMCP tools for AI-driven administration:

| Category | Tools |
|----------|-------|
| **Health** | `get_service_health`, `get_service_metrics`, `check_service_connectivity` |
| **Memory** | `get_memory_stats`, `get_memory_layer_stats`, `get_memory_usage`, `browse_memory` |
| **Agents** | `list_agents`, `get_agent_config`, `update_agent_permissions`, `get_agent_activity` |
| **Traces** | `get_trace_details`, `search_traces`, `get_trace_chain_of_thought`, `get_trace_langfuse` |
| **Analytics** | `get_system_analytics`, `get_error_analytics`, `get_performance_analytics` |
| **Healing** | `detect_errors`, `heal_service`, `get_healing_status` |

## Agent Model

Agent configs stored in View's Django DB (not Brain):

```python
from contextunity.models import Agent

# Query agents
agents = Agent.objects.filter(status="active", tenant_id="my_tenant")

# Agent has: agent_id, agent_name, service, agent_type, status,
#            permissions (JSON), allowed_tools (JSON), denied_tools (JSON),
#            config (JSON), tenant_id
```

Router caches these via `AgentConfigCache` (gRPC call to View on startup).

## Integration Points

- **Brain** — BrainDataClient reads traces, episodes, facts (Redis-cached)
- **Router** — AgentConfigCache pulls agent configs from View
- **All services** — health checks via direct gRPC
- **Langfuse** — cross-reference traces with external Langfuse dashboard (`LANGFUSE_HOST`, `LANGFUSE_PROJECT_ID`)

## Key Config

```bash
DJANGO_SETTINGS_MODULE=config.settings
DATABASE_URL=postgres://user:pass@localhost:5432/view
CU_BRAIN_GRPC_URL=localhost:50051
REDIS_URL=redis://localhost:6379
LANGFUSE_HOST=https://cloud.langfuse.com
LANGFUSE_PROJECT_ID=my-project
```
