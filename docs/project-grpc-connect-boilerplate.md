# Project → ContextUnity gRPC Integration Boilerplate

**How to connect an external project to the ContextUnity platform via gRPC.**

Updated: 2026-02-14
Status: active

---

## Overview

External projects (Django, FastAPI, etc.) connect to ContextRouter via gRPC.
At startup, the project **registers** its tools and graph with Router.
All AI execution (LLM calls, tool execution, graph traversal) happens
**inside Router's process**. The project receives final results back via gRPC.

### Flow

1. **Startup**: Project → `RegisterTools` → Router (tools + graph + DB access)
2. **Per request**: Project → `ExecuteDispatcher` → Router runs graph → result back
3. **Shutdown**: Project → `DeregisterTools` → Router cleans up

### Key Principles

- **Everything executes in Router** — LLM calls, tool execution, graph traversal
- **DB URL passed securely** — sent in payload, stored in closure, never visible to LLM
- **No callbacks** — project sends requests and receives final results
- **Access control** — ContextToken enforces tool permissions per request
- **Model selection** — `model_key` (not API key!) specifies which LLM to use
- **Tool filtering** — `allowed_tools` limits tools visible to LLM per dispatch

---

## Architecture

```
┌─────────────────────────┐          ┌──────────────────────────────────────┐
│  Your Project (Django)  │          │        ContextRouter (:50050)        │
│                         │          │                                      │
│  1. RegisterTools ──────────────→  │  Creates BaseTool instances          │
│     (tool config, DB URL,          │  DB URL stored in closure (secure)   │
│      graph template/config,        │  Graph registered in graph_registry  │
│      planner_prompt)               │  Config stored for prompt injection  │
│                         │          │                                      │
│  2. ExecuteDispatcher ──────────→  │  Runs ReAct agent graph:             │
│     (messages, token,              │  ┌─ agent: LLM + bind_tools         │
│      model_key,                    │  ├─ security: permission check       │
│      allowed_tools)                │  ├─ tools: execute SQL               │
│                         │          │  └─ agent: LLM → final response      │
│     ← result ──────────────────    │                                      │
│                         │          │                                      │
│  3. Display to user     │          │                                      │
└─────────────────────────┘          └──────────────────────────────────────┘
```

---

## Step 1: Register Tools & Graph (apps.py)

Register in Django `AppConfig.ready()` or equivalent startup hook.

```python
# myproject/apps.py
import logging
import os
import threading
import uuid

from django.apps import AppConfig

logger = logging.getLogger(__name__)


class MyProjectConfig(AppConfig):
    name = "myproject"

    def ready(self):
        if os.environ.get("RUN_MAIN") != "true":
            return

        router_url = os.environ.get("CONTEXTROUTER_URL", "")
        if not router_url:
            logger.info("CONTEXTROUTER_URL not set — skipping Router registration")
            return

        threading.Thread(target=self._register_with_router, daemon=True).start()

    def _register_with_router(self):
        """Background thread: register tools and graph with Router."""
        router_url = os.environ.get("CONTEXTROUTER_URL", "localhost:50050")
        database_url = os.environ.get("DATABASE_URL", "")

        if not database_url:
            logger.error("DATABASE_URL not set — cannot register SQL tool")
            return

        try:
            import grpc
            from contextcore import context_unit_pb2, router_pb2_grpc
            from contextcore.tokens import ContextToken
            from contextcore.token_utils import create_grpc_metadata_with_token
        except ImportError:
            logger.warning("contextcore not installed")
            return

        from .prompts import DB_SCHEMA, SYSTEM_PROMPT

        # Auth token — only needs tools:register permission
        token = ContextToken(
            token_id="myproject-service",
            permissions=("tools:register",),
            allowed_tenants=("my_tenant",),
        )
        metadata = create_grpc_metadata_with_token(token)

        payload = {
            "project_id": "my_tenant",
            "tools": [
                {
                    "name": "execute_my_sql",
                    "type": "sql",
                    "description": (
                        "Execute a read-only SQL query against the project database."
                    ),
                    "config": {
                        "database_url": database_url,       # Stays in Router closure, NEVER logged
                        "schema_description": DB_SCHEMA,
                        "read_only": True,
                        "max_rows": 500,
                        "statement_timeout_ms": 5000,
                    },
                }
            ],
            "graph": {
                "name": "my_tenant",
                "template": "sql_analytics",
                "config": {
                    "planner_prompt": SYSTEM_PROMPT,         # Project system prompt (with DB schema)
                    "tool_bindings": ["execute_my_sql"],
                    "max_retries": 2,
                },
            },
        }

        try:
            channel = grpc.insecure_channel(router_url)
            grpc.channel_ready_future(channel).result(timeout=10)
            stub = router_pb2_grpc.RouterServiceStub(channel)

            unit = context_unit_pb2.ContextUnit()
            unit.unit_id = uuid.uuid4().hex
            unit.payload.update(payload)
            unit.security.write.append("tools:register")

            response = stub.RegisterTools(unit, metadata=metadata)
            result = dict(response.payload)

            logger.info(
                "✅ Registered with Router: tools=%s, graph=%s",
                result.get("registered_tools", []),
                result.get("graph", "none"),
            )
            channel.close()

        except Exception as e:
            logger.warning("Router registration failed (will retry on next restart): %s", e)
```

### What happens in Router

1. `RegisterToolsPayload` is parsed from `unit.payload`
2. For each tool: `create_tool_from_config()` creates a LangChain `BaseTool` with DB URL in closure
3. Tools are registered in the global `_tool_registry`
4. Graph config is stored in `_project_configs[project_id]` for prompt injection
5. Graph builder is registered in `graph_registry`

### Security: database_url

`database_url` flows through:
```
project .env → payload → Router create_tool_from_config() → closure in db_executor()
```

It is **NEVER**:
- Visible to LLM (LLM only sees tool name + description + args schema)
- Logged (masked via `safe_log_value()`)
- Accessible via any gRPC endpoint
- Stored in Brain or any persistent storage

---

## Step 2: Dispatch User Messages (views.py)

```python
# myproject/views.py
import json
import logging
import os
import uuid

logger = logging.getLogger(__name__)


def call_router(messages: list[dict]) -> list[dict]:
    """Call ContextRouter ExecuteDispatcher via gRPC.

    Args:
        messages: List of {"role": "user"|"assistant", "content": "..."}

    Returns:
        List of UI components from Router's response.
    """
    import grpc
    from contextcore import context_unit_pb2, router_pb2_grpc
    from contextcore.tokens import ContextToken
    from contextcore.token_utils import create_grpc_metadata_with_token
    from google.protobuf.json_format import MessageToDict

    router_url = os.environ.get("CONTEXTROUTER_URL", "localhost:50050")
    channel = grpc.insecure_channel(router_url)
    stub = router_pb2_grpc.RouterServiceStub(channel)

    # Dispatch token — needs these permissions:
    #   dispatcher:execute — access to ExecuteDispatcher RPC
    #   tool:*             — security guard allows tool calls (REQUIRED!)
    #   brain:read/write   — Router may call Brain internally
    token = ContextToken(
        token_id="myproject-service",
        permissions=(
            "dispatcher:execute",
            "tool:*",
            "brain:read",
            "brain:write",
        ),
        allowed_tenants=("my_tenant",),
    )
    metadata = create_grpc_metadata_with_token(token)

    unit = context_unit_pb2.ContextUnit()
    unit.unit_id = uuid.uuid4().hex
    unit.payload.update({
        "tenant_id": "my_tenant",
        "messages": messages,
        # Filter tools visible to LLM (project tools only, not all 20+ global tools)
        "allowed_tools": ["execute_my_sql", "execute_my_sql_validate"],
        # Model identifier (NOT the API key!) — OPENAI_API_KEY lives in Router .env
        "model_key": os.environ.get("OPENAI_MODEL", "openai/gpt-5-mini"),
    })
    unit.security.read.append("dispatcher:execute")

    try:
        # 180s timeout — ReAct agent makes multiple LLM+tool iterations
        response = stub.ExecuteDispatcher(unit, metadata=metadata, timeout=180)

        # IMPORTANT: Use MessageToDict (not dict()) for deep protobuf→dict conversion
        # dict() leaves nested ListValue/Struct as protobuf objects
        result = MessageToDict(response.payload)

        resp_messages = result.get("messages", [])
        if resp_messages:
            last_msg = resp_messages[-1]
            content = last_msg.get("content", "")
            return [{"type": "text", "content": content}]

        return [{"type": "text", "content": "No response from Router"}]

    except grpc.RpcError as e:
        logger.error("Router gRPC error: %s: %s", e.code(), e.details())
        raise
    finally:
        channel.close()
```

---

## Step 3: Prompts (prompts.py)

```python
# myproject/prompts.py

DB_SCHEMA = """
## Tables
- users (id, name, email, created_at)
- orders (id, user_id → users.id, total, status, created_at)
"""

SYSTEM_PROMPT = f"""You are a data analyst assistant.
You have access to a PostgreSQL database.

{DB_SCHEMA}

Rules:
1. Use execute_my_sql tool to run queries — NEVER output SQL as text
2. Always validate queries first with execute_my_sql_validate
3. Return results in a clear format
"""
```

**Note:** The system prompt is injected as a `SystemMessage` (not `ChatPromptTemplate`),
so literal `{curly braces}` in JSON examples and SQL schema work safely — no escaping needed.

---

## How Prompts Flow Through the System

```
prompts.py: SYSTEM_PROMPT (with DB_SCHEMA embedded)
  ↓
apps.py: payload["graph"]["config"]["planner_prompt"] = SYSTEM_PROMPT
  ↓
Router: RegisterTools → _register_graph() → _project_configs["my_tenant"] = config
  ↓
views.py: ExecuteDispatcher (tenant_id="my_tenant")
  ↓
Router: dispatcher_service → _project_configs["my_tenant"]["planner_prompt"]
  → injected into dispatch_metadata["system_prompt"]
  ↓
agent_node: SystemMessage(content=meta["system_prompt"]) + state["messages"]
  → llm_with_tools.ainvoke(full_messages)
```

---

## Environment Variables

### In your project's `.env`

```bash
# ContextUnity services
CONTEXTROUTER_URL=localhost:50050
CONTEXT_BRAIN_URL=localhost:50051     # optional, for direct Brain access

# Database (sent to Router during registration — stored in closure, never exposed)
DATABASE_URL=postgresql://user:pass@localhost:5432/mydb

# LLM model (identifier only — OPENAI_API_KEY lives in Router .env)
OPENAI_MODEL=openai/gpt-5-mini
```

### In Router's `.env`

```bash
# API keys (NEVER sent over gRPC)
OPENAI_API_KEY=sk-xxx

# Default LLM (used when model_key not provided)
CONTEXTROUTER_DEFAULT_LLM=openai/gpt-5-mini
```

---

## Security Model

### Registration (`RegisterTools`)

| What | Protection |
|------|------------|
| `database_url` | Stored in closure scope, never exposed to LLM or logs |
| Tool constraints | `read_only`, `max_rows`, `statement_timeout_ms` enforced by `validate_sql()` |
| Auth | `ContextToken` with `tools:register` permission |
| Write scope | Requires `tools:register` in ContextUnit SecurityScopes |

### Execution (`ExecuteDispatcher`)

| What | Protection |
|------|------------|
| Tool access | `ContextToken` with `tool:*` (or `tool:{name}`) — checked by `has_tool_access()` |
| Tool filtering | `allowed_tools` in payload — LLM only sees these tools (not all global tools) |
| Scope check | `security_guard_node` validates token permissions per tool call |
| Input guard | ContextShield pre-LLM firewall blocks malicious input |
| Auth | `ContextToken` with `dispatcher:execute` permission |
| Read scope | Requires `dispatcher:execute` in ContextUnit SecurityScopes |
| API keys | `OPENAI_API_KEY` stays in Router `.env` — `model_key` is just an identifier |

---

## Common Mistakes to Avoid

| Mistake | Solution |
|---------|----------|
| Using `dict(response.payload)` | Use `MessageToDict(response.payload)` for nested protobuf Structs |
| Missing `tool:*` in dispatch token | Security guard silently blocks all tool calls → LLM outputs text |
| Not setting `allowed_tools` | LLM sees all 20+ global tools → confused, outputs text instead of tool calls |
| Setting `timeout=60` for dispatch | ReAct agents need 120-180s for multi-iteration LLM+tool flows |
| Using `ChatPromptTemplate` with project prompts | Literal `{braces}` in DB schema break template parsing |
| Passing `OPENAI_API_KEY` in payload | API keys live in Router `.env` only — pass `model_key` identifier instead |
| `json.loads(response.payload)` | Protobuf `Struct` is not JSON bytes — use `MessageToDict()` |

---

## Available Graph Templates

| Template | Pattern | Use case |
|----------|---------|----------|
| `sql_analytics` | ReAct agent with SQL tools | SQL-based analytics |
| `rag_retrieval` | query → retrieve → synthesize | RAG search |
| `dispatcher` | agent → security → tools → agent (loop) | General-purpose |

---

## Standard Ports

| Service | Port | Protocol | Purpose |
|---------|------|----------|---------|
| Router | 50050 | gRPC | AI orchestration |
| Brain | 50051 | gRPC | Knowledge, traces |
| Worker | 50052 | gRPC | Background workflows |

---

## References

- [Router Proto](../services/contextcore/protos/router.proto)
- [Tool Registry](../services/contextrouter/src/contextrouter/modules/tools/__init__.py)
- [SQL Tools](../services/contextrouter/src/contextrouter/service/tool_factory.py)
- [Graph Dispatcher](../services/contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/builder.py)
- [Dispatcher Service](../services/contextrouter/src/contextrouter/service/dispatcher_service.py)
- [Payloads](../services/contextrouter/src/contextrouter/service/payloads.py)
- [Permissions](../services/contextcore/src/contextcore/permissions.py)
- [Projects Overview](projects.md)
