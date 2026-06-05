# ContextView

[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![Django](https://img.shields.io/badge/framework-Django-green.svg)](https://www.djangoproject.com/)
[![License](https://img.shields.io/badge/license-Commercial-red.svg)](LICENSE.md)

ContextView is the **Observability Dashboard** for the [ContextUnity](https://github.com/ContextUnity) ecosystem — admin UI, agent management, trace inspection, memory browsing, and MCP server for AI-driven admin.

> **Enterprise Service** — requires a commercial license.

---

## What it does

- **Dashboard UI** — Django templates for traces, memory, agents, events
- **Agent Management** — CRUD for agent configs, permissions, tool policies
- **Trace Observability** — search/browse traces with Langfuse cross-referencing
- **Memory Browser** — inspect episodic and entity memory across tenants
- **gRPC AdminService** — 18 RPCs for programmatic admin access (`admin.proto`)
- **MCP Server** — 7 FastMCP tools for AI-driven queries
- **Self-Healing** — error detection and automated service recovery

---

## Quick Start

```bash
# Install dependencies
uv sync --group dev

# Run migrations
uv run python manage.py migrate

# Start dashboard (port 8300)
uv run python manage.py runserver 0.0.0.0:8300

# Run tests
uv run --package contextunity-view pytest
```

### MCP Server

```bash
# stdio mode (for Cursor/Claude Desktop)
uv run python -m contextunity.view.mcp.server

# SSE mode (for web clients)
uv run python -m contextunity.view.mcp.server --sse --port 8101
```

---

## Configuration

```bash
# Django
export DJANGO_SETTINGS_MODULE="config.settings"

# Brain connection
export CU_BRAIN_GRPC_URL="localhost:50051"

# Langfuse (trace cross-referencing)
export LANGFUSE_HOST="https://cloud.langfuse.com"
export LANGFUSE_PROJECT_ID="my-project"
```

---

## Further Reading

- **Full Documentation**: [ContextView on Astro Site](../../website/src/content/docs/view.mdx)
- **Agent Boundaries & Golden Paths**: [AGENTS.md](AGENTS.md)

## License

This project is licensed under a commercial license. See [LICENSE.md](LICENSE.md).
