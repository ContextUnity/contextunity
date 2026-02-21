# Project → ContextUnity gRPC Integration Boilerplate

**How to connect an external project to the ContextUnity platform via gRPC.**

Updated: 2026-02-18
Status: active

---

## Overview

External projects (Django, FastAPI, etc.) connect to ContextRouter via gRPC.
At startup, the project **registers** its tools and graph with Router,
then opens a **ToolExecutorStream** — a bidi gRPC stream for remote SQL execution.
LLM orchestration happens in Router's process. SQL execution happens in the project's
process via the stream callback. Database credentials **never leave** the project.

### Flow

1. **Startup**: Project → `RegisterTools` → Router (tools + graph config, _no DB credentials_)
2. **Stream**: Project → `ToolExecutorStream` → bidi stream (project becomes remote SQL executor)
3. **Per request**: Project → `ExecuteDispatcher` → Router runs graph → SQL via stream → result back
4. **Shutdown**: Stream disconnects → Router returns error for SQL tools until reconnected

### Key Principles

- **DSN isolation** — `DATABASE_URL` never leaves the project process
- **LLM orchestration in Router** — LLM calls, graph traversal
- **SQL execution in project** — via ToolExecutorStream bidi callback
- **Access control** — ContextToken enforces tool permissions per request
- **Model selection** — `model_key` (not API key!) specifies which LLM to use
- **Tool filtering** — `allowed_tools` limits tools visible to LLM per dispatch

---

## Architecture

```
┌─────────────────────────┐          ┌──────────────────────────────────────┐
│  Your Project (Django)  │          │        ContextRouter (:50050)        │
│                         │          │                                      │
│  1. RegisterTools ──────────────→  │  Creates tool shell (no DSN)         │
│     (tool config, graph,           │  Graph registered in graph_registry  │
│      NO database_url)              │  Config stored for prompt injection  │
│                         │          │                                      │
│  2. ToolExecutorStream ◄────────►  │  Bidi stream (project = SQL executor)│
│     ready: {project_id, tools}     │  StreamExecutorManager tracks stream │
│                         │          │                                      │
│  3. ExecuteDispatcher ──────────→  │  Runs ReAct agent graph:             │
│     (messages, token,              │  ┌─ agent: LLM + bind_tools         │
│      model_key,                    │  ├─ security: permission check       │
│      allowed_tools)                │  ├─ tools: SQL via stream ◄──────►   │
│     ← result ──────────────────    │  └─ agent: LLM → final response      │
│                         │          │                                      │
│  4. Display to user     │          │                                      │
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

        # Auth token — project-specific registration permission (Three-Layer Security)
        # Layer A: allowed_tenants binds token to this project
        # Layer B: tools:register:{tenant} — granular, project-scoped permission (preferred)
        # Layer C: Redis project registry validates ownership server-side
        token = ContextToken(
            token_id="myproject-service",
            permissions=("tools:register:my_tenant",),  # ← use tenant-specific, not generic tools:register
            allowed_tenants=("my_tenant",),
        )
        metadata = create_grpc_metadata_with_token(token)

        # Tool config — NO database_url!
        # DSN stays in project's process, execution via ToolExecutorStream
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
                        "project_id": "my_tenant",          # For stream routing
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
                    "planner_prompt": SYSTEM_PROMPT,
                    "tool_bindings": ["execute_my_sql"],
                    "max_retries": 2,
                },
            },
        }

        try:
            from contextcore.grpc_utils import create_channel_sync

            channel = create_channel_sync(router_url)
            grpc.channel_ready_future(channel).result(timeout=10)
            stub = router_pb2_grpc.RouterServiceStub(channel)

            from contextcore import ContextUnit
            from contextcore.sdk.models import SecurityScopes

            unit = ContextUnit(
                payload=payload,
                provenance=["myproject:register_tools"],
                security=SecurityScopes(write=["tools:register"]),
            )
            pb = unit.to_protobuf(context_unit_pb2)

            response = stub.RegisterTools(pb, metadata=metadata)
            result = dict(response.payload)

            logger.info(
                "✅ Registered with Router: tools=%s, graph=%s",
                result.get("registered_tools", []),
                result.get("graph", "none"),
            )
            channel.close()

        except Exception as e:
            logger.warning("Router registration failed: %s", e)
            return

        # Step 2: Open bidi stream — project becomes remote SQL executor
        # DSN stays in this process, execution via ToolExecutorStream 
        try:
            from myproject.stream_executor import start_executor_stream

            start_executor_stream(
                router_url=router_url,
                database_url=database_url,
                project_id="my_tenant",
                tool_names=["execute_my_sql"],
            )
            logger.info("✅ Stream executor started")
        except Exception as e:
            logger.warning("Stream executor failed to start: %s", e)
```

### What happens in Router

1. `RegisterToolsPayload` is parsed from `unit.payload`
2. For each tool: `create_tool_from_config()` creates a LangChain `BaseTool` with `db_executor` closure
3. The `db_executor` checks `StreamExecutorManager` on every call — if project's stream is connected, SQL is sent via the stream; otherwise returns error
4. Graph config is stored in `_project_configs[project_id]` for prompt injection
5. Graph builder is registered in `graph_registry`

### Security: DSN isolation

`DATABASE_URL` **never leaves the project process**:
- Not sent in `RegisterTools` payload
- Not stored in Router's memory
- Not accessible via any gRPC endpoint
- Not visible to LLM (LLM only sees tool name + description + args schema)

SQL flows through ToolExecutorStream:
```
Router: LLM generates SQL → db_executor() → StreamExecutorManager.execute()
  → bidi stream → Project: validate_sql() + psycopg.execute()
  → bidi stream → Router: result
```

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
    #   dispatcher:execute         — access to ExecuteDispatcher RPC
    #   tool:{name}                — specific tool permission (tool:* works but logs warning)
    #   brain:read                 — Router reads traces + knowledge internally
    token = ContextToken(
        token_id="myproject-service",
        permissions=(
            "dispatcher:execute",
            "tool:execute_my_sql",  # ← specific tool permission (preferred; SecureTool enforces per-call)
            "brain:read",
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

# Database (stays in project process — used by ToolExecutorStream for local SQL execution)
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

### Registration (`RegisterTools`) — Three-Layer Security

| What | Protection |
|------|------------|
| DSN isolation | `DATABASE_URL` stays in project's process — never sent to Router |
| Tool constraints | `read_only`, `max_rows`, `statement_timeout_ms` enforced by project's `validate_sql()` |
| Layer A | `params.project_id ∈ token.allowed_tenants` — tenant binding |
| Layer B | Token has `tools:register:{project_id}` — project-specific permission |
| Layer C | Redis project registry confirms ownership (first-writer wins) |

### Stream (`ToolExecutorStream`)

| What | Protection |
|------|------------|
| Stream auth | `stream_secret` generated by Router at registration, returned once and deleted after verify |
| SQL validation | Project validates SQL before execution (SELECT/WITH only, forbidden funcs blocked) |
| Caller context | `caller_tenant` + `caller_user` forwarded in each execute message for project-side enforcement |
| Timeouts | Statement timeout + row limits applied per tool config |
| Reconnection | Exponential backoff (2s → 30s max), re-registers on reconnect to get fresh stream_secret |

### Execution (`ExecuteDispatcher`)

| What | Protection |
|------|------------|
| Tool access | `ContextToken` with `tool:{name}` — checked by `SecureTool._enforce_permission()` per call |
| Tenant isolation | `SecureTool.bound_tenant` — blocks cross-tenant tool execution (+ Brain RLS backup) |
| Tool filtering | `allowed_tools` in payload — LLM only sees these tools (not all global tools) |
| Scope check | `security_guard_node` validates token permissions + ToolRisk per tool |
| Input guard | ContextShield pre-LLM firewall blocks injection/jailbreak attempts |
| Auth | `ContextToken` with `dispatcher:execute` — verified at service boundary |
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
| Passing `database_url` in tool config | DB credentials should stay in project — use ToolExecutorStream instead |
| Not opening ToolExecutorStream | SQL tools will return error if the stream is not connected |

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
