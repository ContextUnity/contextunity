---
name: New ContextUnity Project
description: How to create a new project that uses ContextUnity services correctly
---

# Creating a New ContextUnity Project

This skill guides you through creating a project that integrates with ContextUnity services (Router, Brain, Worker).

> **Golden reference**: `cu-projects/nszu` — a production Django app using Router dispatch with SQL tools. Study it for real-world patterns.

## Architecture Overview

```
┌──────────────────┐     gRPC :50050     ┌────────────────┐
│  Your Project    │────────────────────→│ ContextRouter   │ (AI dispatch)
│  (Django / CLI)  │                     │ - tool calling  │
│                  │     gRPC :50051     │ - LLM routing   │
│  contextcore SDK │────────────────────→│ ContextBrain    │ (knowledge store)
└──────────────────┘                     └────────────────┘
```

Projects are **consumers** — they use Router for AI and Brain for data via gRPC.
They live in `~/Projects/cu-projects/<name>/`, **not** inside the monorepo.

## Project Types

### Type A: Django Web App (like NSZU)

```
cu-projects/my_project/
├── src/
│   ├── my_project/           # Django project package
│   │   ├── settings.py
│   │   ├── urls.py
│   │   └── wsgi.py
│   ├── chat/                 # App with AI chat
│   │   ├── apps.py           # Router registration on startup
│   │   ├── views.py          # Dispatch endpoint
│   │   ├── prompts.py        # DB schema + system prompt
│   │   ├── urls.py
│   │   └── templates/chat/
│   ├── core/                 # Business logic app
│   └── manage.py
├── pyproject.toml
├── example.env
├── mise.toml
├── docker-compose.yml
└── uv.lock
```

### Type B: Standalone Agent (CLI / Temporal worker)

```
cu-projects/my_agent/
├── src/my_agent/
│   ├── __init__.py
│   ├── __main__.py           # CLI entry point (Typer)
│   ├── config.py             # Pydantic settings
│   ├── brain.py              # BrainClient wrapper
│   └── workflows/            # Temporal workflows (if needed)
│       ├── __init__.py
│       ├── main.py
│       └── activities.py
├── pyproject.toml
├── example.env
└── mise.toml
```

---

## Step 1: pyproject.toml

```toml
[project]
name = "my_project"
version = "0.1.0"
description = "My Project — <one-line description>"
requires-python = ">=3.13"
dependencies = [
    # Your framework deps
    "django>=5.1",
    "psycopg[binary]>=3.2.0",
    "pydantic>=2.6.0",
    "pydantic-settings>=2.12.0",
    # ... your other deps
]

[project.optional-dependencies]
dev = [
    "ruff>=0.4.0",
    "pytest>=9.0.0",
]
ai = [
    "contextcore",    # ContextUnity kernel — provides gRPC stubs + SDK
]

[build-system]
requires = ["setuptools>=61.0"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["src"]

# CRITICAL: path to contextcore in the monorepo
[tool.uv.sources]
contextcore = { path = "../../contextunity/services/contextcore", editable = true }

[tool.ruff]
line-length = 100
target-version = "py313"

[tool.ruff.lint]
select = ["E", "F", "I", "UP"]
```

**Key points:**
- `contextcore` is an **optional dependency** (`ai` extra) — the project works without AI features
- Path `../../contextunity/services/contextcore` assumes `cu-projects/my_project/` layout
- Install with `uv sync --extra ai` to get gRPC stubs and SDK

---

## Step 2: example.env

```bash
# ── Database ──────────────────────────────────────────────────────
DATABASE_URL=postgres://user:password@localhost:5432/mydb

# ── Django ────────────────────────────────────────────────────────
SECRET_KEY=dev-insecure-key-change-in-production
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

# ── AI / Chat ────────────────────────────────────────────────────
OPENAI_API_KEY=sk-...
OPENAI_MODEL=openai/gpt-5-mini

# ── ContextUnity Services ────────────────────────────────────────
CONTEXTROUTER_URL=localhost:50050
CONTEXT_BRAIN_URL=localhost:50051

# ── Router Fallback (Optional) ───────────────────────────────────
# If the primary OPENAI_MODEL fails, router will try these in order.
CONTEXTROUTER_FALLBACK_MODELS=anthropic/claude-3-haiku-20240307,vertex/gemini-2.5-flash
CONTEXTROUTER_FALLBACK_MODELS_KEYS=sk-ant-...,...

# ── Langfuse (per-project tracing) ───────────────────────────────
# Set to true to enable Router tracing for this project.
# Traces are disabled by default — Router only traces when project says so.
LANGFUSE_ENABLED=false
# LANGFUSE_PROJECT_ID=<your-langfuse-project-id>
```

> **Important:** `OPENAI_API_KEY` lives in **Router's** `.env`, not yours.
> Your project only needs `OPENAI_MODEL` (model identifier, not API key).

---

## Step 3: Router Registration (apps.py)

Register your tools and graph on Django startup:

```python
import logging
import os
import threading

from django.apps import AppConfig

logger = logging.getLogger(__name__)


class ChatConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "chat"

    def ready(self):
        """Register tools with ContextRouter on startup."""
        # Only in Django's main process (not autoreload child)
        if os.environ.get("RUN_MAIN") != "true":
            return

        router_url = os.environ.get("CONTEXTROUTER_URL", "")
        if not router_url:
            logger.info("CONTEXTROUTER_URL not set — skipping registration")
            return

        # Background thread so Django startup isn't blocked
        thread = threading.Thread(target=self._register, daemon=True)
        thread.start()

    def _register(self):
        import uuid

        router_url = os.environ.get("CONTEXTROUTER_URL", "localhost:50050")
        database_url = os.environ.get("DATABASE_URL", "")

        try:
            import grpc
            from contextcore import context_unit_pb2, router_pb2_grpc
            from contextcore.tokens import ContextToken
            from contextcore.token_utils import create_grpc_metadata_with_token
        except ImportError:
            logger.warning("contextcore not installed — run: uv sync --extra ai")
            return

        from .prompts import DB_SCHEMA, SYSTEM_PROMPT

        # Auth token — project-specific registration permission
        token = ContextToken(
            token_id="myproject-service",
            permissions=("tools:register:my_tenant",),  # Project-specific (preferred)
            allowed_tenants=("my_tenant",),               # Layer A: tenant binding
        )
        metadata = create_grpc_metadata_with_token(token)

        payload = {
            "project_id": "my_tenant",
            "tools": [
                {
                    "name": "execute_my_sql",
                    "type": "sql",
                    "description": "Execute read-only SQL against project database.",
                    "config": {
                        "database_url": database_url,   # Stays in Router closure, never to LLM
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
                    # Optional: Project-specific fallback models
                    "fallback_models": os.environ.get("CONTEXTROUTER_FALLBACK_MODELS", ""),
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
            logger.info("✅ Registered with Router: %s", dict(response.payload))
            channel.close()
        except Exception as e:
            logger.warning("Router registration failed: %s", e)
```

---

## Step 4: Dispatch User Messages (views.py)

```python
import json
import logging
import os
import uuid

from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

logger = logging.getLogger(__name__)


@require_http_methods(["POST"])
def chat_send(request):
    body = json.loads(request.body)
    message = body.get("message", "").strip()
    history = body.get("history", [])

    # Sanitize history — last 10 messages, role + content only
    messages = []
    for h in history[-10:]:
        if isinstance(h, dict) and "role" in h and "content" in h:
            messages.append({"role": h["role"], "content": h["content"][:5000]})
    messages.append({"role": "user", "content": message})

    try:
        response_text = _call_router(messages)
    except Exception:
        logger.exception("Router call failed")
        response_text = "⚠️ Помилка з'єднання з Router"

    return JsonResponse({"response": response_text})


def _call_router(messages: list[dict]) -> str:
    """Call ContextRouter ExecuteDispatcher via gRPC."""
    import grpc
    from contextcore import context_unit_pb2, router_pb2_grpc
    from contextcore.tokens import ContextToken
    from contextcore.token_utils import create_grpc_metadata_with_token
    from google.protobuf.json_format import MessageToDict

    router_url = os.environ.get("CONTEXTROUTER_URL", "localhost:50050")
    channel = grpc.insecure_channel(router_url)
    stub = router_pb2_grpc.RouterServiceStub(channel)

    # Token needs dispatcher:execute + tool:* + brain:read/write
    token = ContextToken(
        token_id="myproject-service",
        permissions=(
            "dispatcher:execute",
            "tool:*",          # Security guard checks per-tool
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
        "allowed_tools": ["execute_my_sql", "execute_my_sql_validate"],
        "model_key": os.environ.get("OPENAI_MODEL", "openai/gpt-5-mini"),
        # Per-project Langfuse tracing (Router reads these from metadata)
        "metadata": {
            "langfuse_enabled": os.environ.get("LANGFUSE_ENABLED", "false").lower() in ("true", "1"),
            "langfuse_project_id": os.environ.get("LANGFUSE_PROJECT_ID", ""),
        },
    })
    unit.security.read.append("dispatcher:execute")

    try:
        # 180s timeout — ReAct agent may need multiple LLM+tool iterations
        response = stub.ExecuteDispatcher(unit, metadata=metadata, timeout=180)

        # CRITICAL: Use MessageToDict for nested protobuf Struct conversion
        result = MessageToDict(response.payload)

        resp_messages = result.get("messages", [])
        if resp_messages:
            return resp_messages[-1].get("content", "No response")
        return "No response"
    finally:
        channel.close()
```

---

## Step 5: Prompts File (prompts.py)

```python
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
3. Return results in a clear, user-friendly format
"""
```

> **Note:** The system prompt is injected as a `SystemMessage`, not a template.
> Literal `{braces}` in JSON/SQL examples work without escaping.

---

## Step 6: Brain SDK Integration (brain.py)

For direct knowledge store access (search, upsert):

```python
from contextcore import BrainClient

# Initialize once, reuse across requests
brain = BrainClient(host="localhost:50051")


async def search(tenant_id: str, query: str, limit: int = 10):
    """Semantic search across Brain knowledge."""
    return await brain.search(
        tenant_id=tenant_id,
        query_text=query,
        limit=limit,
    )


async def save(tenant_id: str, content: str, source_type: str):
    """Upsert content to Brain."""
    return await brain.upsert(
        tenant_id=tenant_id,
        content=content,
        source_type=source_type,
        metadata={"source": "my_project"},
    )
```

---

## Step 7: mise.toml (Task Runner)

```toml
[tools]
python = "3.13"
uv = "latest"

[env]
DJANGO_SETTINGS_MODULE = "my_project.settings"

[tasks.up]
description = "Start DB + Django dev server"
run = """
docker compose up -d
echo "⏳ Waiting for PostgreSQL..."
until docker compose exec db pg_isready 2>/dev/null; do sleep 1; done
echo "✅ PostgreSQL ready"
cd src && uv run python manage.py runserver 0.0.0.0:8000
"""

[tasks.serve]
description = "Django dev server only"
run = "cd src && uv run python manage.py runserver 0.0.0.0:8000"

[tasks.migrate]
description = "Run Django migrations"
run = "cd src && uv run python manage.py migrate"

[tasks.lint]
description = "Run linter"
run = "uv run ruff check src/"

[tasks.format]
description = "Format code"
run = "uv run ruff format src/"

[tasks.test]
description = "Run tests"
run = "uv run pytest"
```

---

## Token Permissions Reference

| Operation | Required Permissions | When |
|---|---|---|
| Register tools | `tools:register:{tenant}` | Django startup (apps.py) |
| Dispatch (execute AI) | `dispatcher:execute`, `tool:execute_my_sql`, `brain:read` | Per-request (views.py) |
| Brain search only | `brain:read` | Direct SDK calls |
| Brain write | `brain:read`, `brain:write` | Direct SDK calls |

### Security Model (Three-Layer Registration)

When `SECURITY_ENABLED=true` on Router, `RegisterTools` enforces:

| Layer | What | Fails if |
|-------|------|----------|
| **A** | `project_id ∈ token.allowed_tenants` | Token doesn't own the project |
| **B** | `tools:register:{project_id}` permission | Missing registration permission |
| **C** | Redis project registry (server-side) | Different owner already registered |

**SecureTool enforcement:** Every registered tool is wrapped in `SecureTool` with `bound_tenant=project_id`. At execution time:
- Token must have `tool:{name}` permission
- Token must have `project_id` in `allowed_tenants`
- No token → `PermissionError` (fail-closed)
- `admin:all` permission bypasses tenant isolation (dashboard use)

---

## Common Mistakes

| Mistake | Fix |
|---------|-----|
| `OPENAI_API_KEY` in your `.env` | API keys live in **Router's** `.env` only |
| `dict(response.payload)` | Use `MessageToDict(response.payload)` for nested protobuf |
| `timeout=60` for dispatch | ReAct agents need **120–180s** for multi-iteration flows |
| Not filtering `allowed_tools` | LLM sees all 20+ tools and gets confused — filter to yours |
| `ChatPromptTemplate` with `{braces}` | Router uses `SystemMessage` directly — safe for JSON/SQL |
| Missing `tool:execute_my_sql` in dispatch token | Security guard blocks tool calls — use specific permissions |
| Using `tool:*` wildcard in production | Overly permissive — use `tool:execute_my_sql` instead |
| `contextcore` as main dependency | Make it optional (`ai` extra) — project should work without AI |
| `from contextcore.sdk import ...` | Use `from contextcore import BrainClient` (top-level re-export) |
| `tools:register` without tenant suffix | Use `tools:register:{tenant}` for project-specific access |
| Missing `allowed_tenants` in registration token | Layer A rejects the registration request |
| Forgetting `langfuse_enabled` in metadata | Router **disables** tracing by default — must opt-in |
| `LANGFUSE_*` keys in Router `.env` per-project | Per-project settings go in **project's** `.env`, not Router's |

---

## Testing Checklist

- [ ] `uv sync --extra ai` installs contextcore without errors
- [ ] Router registration logs `✅ Registered with Router` on startup
- [ ] Dispatch returns tool-executed results (not raw SQL text)
- [ ] `model_key` appears in Router logs (not API key)
- [ ] `MessageToDict` used for response parsing
- [ ] Token permissions match required operations
- [ ] `CONTEXTROUTER_URL` and `CONTEXT_BRAIN_URL` in example.env
- [ ] `LANGFUSE_ENABLED` and `LANGFUSE_PROJECT_ID` in example.env
- [ ] `langfuse_enabled` passed in request metadata (or Langfuse tracing will be off)
