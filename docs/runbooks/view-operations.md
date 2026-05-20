# View Service Operations Runbook

This guide covers operational commands, RPC services, and MCP tool listings for the ContextView dashboard service.

## Operations & Execution

### Start Django Observability Server
```bash
cd services/view
uv run python src/manage.py runserver
```

### Start FastMCP stdio Server (Command Line / Cursor CLI)
```bash
cd services/view
uv run python -m contextunity.view.mcp.server
```

### Start FastMCP SSE Server (Web Interfaces)
```bash
cd services/view
uv run python -m contextunity.view.mcp.server --sse --port 8101
```

### Run Unit Tests
```bash
cd services/view
uv run --package contextunity-view pytest
```

---

## AdminService gRPC Interface

ContextView exposes an `AdminService` gRPC interface (defined in `view.proto` under packages/core) offering 14 core RPCs:

### 1. Agent Management
* `ListAgents` — Query registered agents.
* `GetAgentConfig` — Retrieve agent config values.
* `UpdateAgentPermissions` — Save allowed permissions list.
* `UpdateAgentTools` — Save allowed/denied tools list.
* `GetAgentActivity` — Fetch agent step logs.

### 2. Trace Observability
* `GetTraceDetails` — Get full LangGraph trace data.
* `SearchTraces` — Filter execution histories by service, agent, status, and time.
* `GetTraceLangfuse` — Resolve corresponding Langfuse dashboard deep links.

### 3. Memory Diagnostics
* `GetMemoryStats` — Count entities and facts inside ContextBrain.
* `BrowseMemory` — View details of episodic memories.

### 4. Service Supervision
* `GetServiceHealth` — Fetch health state of active services.
* `GetServiceMetrics` — Query performance counters.

---

## AI Administration Tools (FastMCP)

The FastMCP server exposes 20+ tools categorized into 6 core functions:

| Category | Available Tools |
|---|---|
| **Health** | `get_service_health`, `get_service_metrics`, `check_service_connectivity` |
| **Memory** | `get_memory_stats`, `get_memory_layer_stats`, `get_memory_usage`, `browse_memory` |
| **Agents** | `list_agents`, `get_agent_config`, `update_agent_permissions`, `get_agent_activity` |
| **Traces** | `get_trace_details`, `search_traces`, `get_trace_chain_of_thought`, `get_trace_langfuse` |
| **Analytics** | `get_system_analytics`, `get_error_analytics`, `get_performance_analytics` |
| **Healing** | `detect_errors`, `heal_service`, `get_healing_status` |
