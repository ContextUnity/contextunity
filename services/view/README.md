# ContextView

**Observability Dashboard for ContextUnity** — admin UI, memory inspection, agent traces, and Langfuse cross-referencing.

[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![Django](https://img.shields.io/badge/framework-Django-green.svg)](https://www.djangoproject.com/)
[![GitHub](https://img.shields.io/badge/GitHub-ContextUnity-black.svg)](https://github.com/ContextUnity/cu.view)

> Part of the [ContextUnity](https://contextunity.dev) service mesh.

## Overview

cu.view provides operator-facing tooling for the ContextUnity ecosystem:

- **Agent Management** — CRUD for agent configurations, permissions, tool policies
- **Trace Observability** — search/browse agent traces, Langfuse cross-referencing
- **Memory Browsing** — inspect episodic and entity memory across tenants
- **Service Health** — aggregated health checks, connectivity tests
- **MCP Server** — FastMCP-based tool server for AI-driven admin

## Architecture

```
src/contextunity/
├── service/
│   ├── admin_service.py   ← gRPC AdminService (14 RPCs)
│   └── server.py          ← gRPC server setup
├── api/
│   └── admin_client.py    ← AdminClient SDK (gRPC)
├── mcp/
│   └── server.py          ← FastMCP tools (20+ tools)
├── data/
│   └── brain_client.py    ← BrainDataClient (read from Brain)
├── models.py              ← Agent model (Django ORM)
├── monitoring/            ← Health check aggregation
├── analytics/             ← System analytics
└── healing/               ← Self-healing logic
```

## Quick Start

```bash
# Install
uv add cu.view

# Run MCP server (stdio mode for Cursor/Claude Desktop)
uv run python -m contextunity.mcp.server

# Run MCP server (SSE mode for web clients)
uv run python -m contextunity.mcp.server --sse --port 8101
```

## Configuration

```bash
# Brain connection
export CU_BRAIN_GRPC_URL="localhost:50051"

# Langfuse (for trace cross-referencing)
export LANGFUSE_HOST="https://cloud.langfuse.com"
export LANGFUSE_PROJECT_ID="my-project"
```

## Documentation

- [Technical Reference](./cu.view-fulldoc.md) — architecture deep-dive

## ContextUnity Ecosystem

| Service | Role | Documentation |
|---|---|---|
| [cu.core](https://cu.core.dev) | Shared kernel — types, protocols, contracts | [cu.core.dev](https://cu.core.dev) |
| [cu.brain](https://cu.brain.dev) | Semantic memory — knowledge & vector storage | [cu.brain.dev](https://cu.brain.dev) |
| [cu.router](https://cu.router.dev) | Agent orchestration — LangGraph + plugins | [cu.router.dev](https://cu.router.dev) |
| [cu.worker](https://cu.worker.dev) | Durable workflows — Temporal infrastructure | [cu.worker.dev](https://cu.worker.dev) |
| **cu.view** | Observability — admin UI, traces, MCP | *you are here* |

## License

This project is licensed under the terms specified in [LICENSE.md](LICENSE.md).
