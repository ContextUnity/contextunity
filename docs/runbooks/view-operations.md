# ContextForge Operations Runbook

This guide covers operational commands and MCP tool listings for ContextForge. The old ContextView service was merged into `services/forge`; `view` remains only as a deprecated alias in local startup scripts.

## Operations & Execution

### Start Dashboard

```bash
uv run --package contextunity-forge python -m contextunity.forge
```

The Starlette dashboard listens on `127.0.0.1:8300` by default.

### Start FastMCP stdio Server

```bash
uv run --package contextunity-forge python -m contextunity.forge mcp
```

### Start FastMCP HTTP/SSE Server

```bash
uv run --package contextunity-forge python -m contextunity.forge mcp --http
```

HTTP/SSE MCP binds loopback by default on port `8301` and requires `CU_FORGE_MCP_BEARER` unless `FORGE_MCP_INSECURE=1` is explicitly set.

### Run Tests

```bash
uv run pytest services/forge/tests -q
```

## Brain Admin Access

Forge does not host a separate AdminService gRPC server and does not query Brain's database directly. Dashboard and MCP observability tools call ContextBrain Admin RPCs through `services/forge/src/contextunity/forge/data/brain_admin_client.py`.

## AI Administration Tools (FastMCP)

| Category | Available Tools |
|----------|-----------------|
| **Observability** | `search_traces`, `get_trace_details`, `list_tenants`, `get_filter_options`, `get_analytics_summary`, `get_system_analytics`, `get_knowledge_nodes`, `get_memory_layer_stats`, `search_episodes` |
| **DevTools** | `run_ruff`, `run_tests`, `list_services`, `get_service_structure`, `get_service_fulldoc` |
| **Docs** | `search_docs`, `get_doc`, `list_docs`, `doc_stats` |
| **Ingestion** | `refresh_docs`, `check_staleness`, `cleanup_stale` |

## Dashboard Routes

| Route | Purpose |
|-------|---------|
| `/` | Overview |
| `/traces/` | Trace search |
| `/traces/{trace_id}/` | Trace detail |
| `/agents/` | Agent records |
| `/agents/hierarchy/` | Agent hierarchy |
| `/events/` | Event search |
| `/memory/` | Memory statistics |
| `/memory/events/` | Episodic event search |
| `/api/chart-data/` | Chart data API |
| `/grid/preferences/` | Grid preference persistence |
