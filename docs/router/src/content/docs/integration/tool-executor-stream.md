---
title: ToolExecutorStream — Remote SQL Execution
description: How projects connect to Router and execute SQL via bidirectional gRPC stream. Database credentials never leave the project boundary.
---

Projects register their SQL tools with the Router, then open a **ToolExecutorStream** — a bidirectional gRPC stream that allows Router to send SQL execution requests back to the project.

**Key principle:** The project's `DATABASE_URL` never leaves its process. Router has _zero_ access to the database — it only sends SQL text and receives result rows.

## Overview

```
Project (e.g. NSZU)                    ContextRouter
     │                                       │
     ├── RegisterTools ──────────────────►    │  Creates tool shell (no DSN)
     │   {project_id, tools, graph}          │
     │                                       │
     ├── ToolExecutorStream ◄────────────►   │  Bidi stream opens
     │   ready: {project_id, tools}          │
     │                                       │
     │   ... user sends chat message ...     │
     │                                       │
     │  ◄── execute: {tool, sql, id}  ───────┤  Router sends SQL via stream
     │                                       │
     │  ──► result: {columns, rows, id} ─────┤  Project executes locally
     │                                       │
```

## How It Works

### 1. Registration (one-time)

The project registers its tools and graph with Router. The tool config includes `project_id` for stream routing — but **no database credentials**:

```python
from contextcore import ContextUnit
from contextcore.tokens import ContextToken
from contextcore.token_utils import create_grpc_metadata_with_token

token = ContextToken(
    token_id="my-project",
    permissions=("tools:register",),
    allowed_tenants=("my_project",),
)

stub.RegisterTools(
    ContextUnit(payload={
        "project_id": "my_project",
        "tools": [{
            "name": "execute_sql",
            "type": "sql",
            "description": "Execute a read-only SQL query...",
            "config": {
                "project_id": "my_project",
                "schema_description": "CREATE TABLE ...",
                "read_only": True,
                "max_rows": 500,
                "statement_timeout_ms": 5000,
            }
        }],
        "graph": {
            "name": "my_project",
            "template": "sql_analytics",
            "config": {
                "planner_prompt": "...",
                "tool_bindings": ["execute_sql"],
            }
        }
    }).to_protobuf(),
    metadata=create_grpc_metadata_with_token(token),
)
```

### 2. Open Stream (background thread)

After registration, the project opens a bidirectional stream. This runs in a daemon thread with automatic reconnection:

```python
from chat.stream_executor import start_executor_stream

# Starts daemon thread — auto-reconnects on disconnect
start_executor_stream(
    router_url="router.example.com:50050",
    database_url="postgresql://user:pass@localhost/mydb",  # stays local
    project_id="my_project",
    tool_names=["execute_sql"],
)
```

### 3. Execution Flow

When a user sends a question via the chat:

1. **Router** receives the message and invokes the LangGraph agent
2. The agent generates SQL via the planner prompt
3. The `db_executor` closure in Router checks `StreamExecutorManager`
4. If the project's stream is connected, Router sends `execute` via the stream
5. **Project** receives the SQL, validates it (SELECT/WITH only), and executes locally
6. Project sends `result` back through the stream
7. Router returns the data to the LLM for formatting

## Stream Protocol

Messages are sent as `ContextUnit` protobuf messages with `action` field in the payload.

### Project → Router

| Action | Fields | Description |
|--------|--------|-------------|
| `ready` | `project_id`, `tools: [...]` | Announces the project and its tools |
| `result` | `request_id`, `columns`, `rows`, `row_count` | SQL execution result |
| `error` | `request_id`, `error: "..."` | Execution failure |
| `heartbeat` | — | Keep-alive signal |

### Router → Project

| Action | Fields | Description |
|--------|--------|-------------|
| `execute` | `tool`, `request_id`, `args: {sql: "..."}` | SQL execution request |
| `keepalive` | — | Keep-alive signal |

## Security

| Concern | How It's Handled |
|---------|------------------|
| **DSN isolation** | `DATABASE_URL` never leaves the project process |
| **Registration auth** | `tools:register` write scope required |
| **Stream auth** | `tools:execute` permission in ContextToken |
| **SQL validation** | Project validates SQL before execution (SELECT/WITH only) |
| **Timeouts** | Statement timeout + row limits per tool config |
| **Reconnection** | Exponential backoff (2s → 30s max) |

## Architecture (Router Side)

### StreamExecutorManager

Singleton that tracks active bidi streams from all projects:

```python
from contextrouter.service.stream_executors import get_stream_executor_manager

manager = get_stream_executor_manager()

# Check if a project's stream is connected
manager.is_available("my_project", "execute_sql")  # True/False

# Execute SQL (async, with timeout)
result = await manager.execute("my_project", "execute_sql", {"sql": "SELECT ..."})
```

### Tool Factory

`tool_factory.py` creates a `db_executor` closure for each registered SQL tool. The closure checks `StreamExecutorManager` on every invocation — projects can connect and disconnect dynamically without re-registering tools:

```python
def db_executor(sql: str) -> dict:
    manager = get_stream_executor_manager()

    if not manager.is_available(project_id, tool_name):
        return {"error": "Project stream not connected"}

    return await manager.execute(project_id, tool_name, {"sql": sql})
```

### StreamMixin

The `StreamMixin` in `service/mixins/stream.py` implements the `ToolExecutorStream` RPC handler:

- Receives `ready` message → registers project in `StreamExecutorManager`
- Receives `result`/`error` → resolves pending futures
- Yields `execute` requests from the send queue
- Sends `keepalive` messages every 30 seconds

## Error Handling

| Scenario | Behavior |
|----------|----------|
| Stream not connected | Tool returns `{"error": "Project stream not connected"}` |
| SQL execution timeout | Tool returns `{"error": "timeout"}` after 30s |
| Stream disconnects mid-query | Pending futures are cancelled with `ConnectionError` |
| Project sends invalid SQL | Project's `validate_sql()` raises before execution |
| Multiple rapid disconnects | Exponential backoff prevents connection storms |

## Design Philosophy

This pattern is intentionally **generalized**. While currently used for SQL execution, the bidi stream mechanism can extend to any tool type where execution must happen in the project's environment:

- **File access** — read project-local files
- **API calls** — use project-specific API keys
- **Compute** — run project-specific models

The same pattern can also apply to Worker-based executions in the future.
