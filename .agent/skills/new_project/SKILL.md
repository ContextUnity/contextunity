---
name: New ContextUnity Project
description: How to create a new project that uses ContextUnity services correctly
---

# Creating a New ContextUnity Project

This skill guides you through creating a project that integrates with ContextUnity services (Router, Brain, Shield).

> **Golden reference**: `cu-projects/nszu` — a production Django app using Router dispatch with SQL tools and Shield key sync. Study it for real-world patterns.

## Architecture Overview

```
┌──────────────────┐     gRPC :50050     ┌────────────────┐
│  Your Project    │────────────────────→│ ContextRouter   │ (AI dispatch)
│  (Django / CLI)  │                     │ - tool calling  │
│                  │     gRPC :50051     │ - LLM routing   │
│  contextcore SDK │────────────────────→│ ContextBrain    │ (knowledge store)
│                  │                     │                 │
│ On startup:      │     gRPC :50054     │ ContextShield   │ (secret store)
│ sync keys → ─────│────────────────────→│ - API keys      │
└──────────────────┘                     └────────────────┘
```

Projects are **consumers** — they use Router for AI and Brain for data via gRPC.
They live in `~/Projects/cu-projects/<name>/`, **not** inside the monorepo.

### API Key Architecture

**Every project manages its own model + API key pairs.** Router does NOT store project keys.

```
Startup Flow:
Project .env → settings.py → RegisterTools → gets shield_url from Router
  → PutSecret({tenant}/api_keys/{provider}, key) → Shield

Runtime Flow:
Router → get_llm_with_fallback(model_key)
  → shield_get_secret({tenant}/api_keys/{provider})
  → creates LLM with project's API key

Shield unavailable fallback:
Router → shield_get_secret fails
  → uses Router's own env key (INCEPTION_API_KEY, OPENAI_API_KEY, etc.)
```

This means:
- **With Shield**: Full tenant isolation. Each project has its own keys per provider.
- **Without Shield**: Falls back to Router's env keys. Works for simple single-project setups.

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
│   │   ├── apps.py           # Router registration + Shield key sync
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

# ── ContextUnity Services ────────────────────────────────────────
CONTEXTROUTER_URL=localhost:50050
CONTEXT_BRAIN_URL=localhost:50051
CU_TENANT_ID=my_project

# ===== AI Model & Credentials (synced to Shield) =====
# Keys are auto-synced to ContextShield at startup.
# Router resolves them at runtime via Shield → provider env fallback.
#
# Default model for this project's AI tasks:
CONTEXTROUTER_DEFAULT_MODEL=mercury-2
CONTEXTROUTER_DEFAULT_MODEL_KEY=sk-inception-...

# Fallback models (comma-separated, matched with keys positionally):
# CONTEXTROUTER_FALLBACK_MODELS=openai/gpt-5-mini,vertex/gemini-2.5-flash
# CONTEXTROUTER_FALLBACK_MODELS_KEYS=sk-openai-...,<vertex-uses-gcloud-auth>

# Per-node model overrides (optional, for multi-node graphs like sql_analytics):
# CONTEXTROUTER_PLANNER_MODEL=openai/gpt-5-mini
# CONTEXTROUTER_PLANNER_MODEL_KEY=sk-openai-...
# CONTEXTROUTER_VERIFIER_MODEL=
# CONTEXTROUTER_VERIFIER_MODEL_KEY=
# CONTEXTROUTER_VISUALIZER_MODEL=
# CONTEXTROUTER_VISUALIZER_MODEL_KEY=

# ── Langfuse (per-project tracing) ───────────────────────────────
LANGFUSE_ENABLED=false
# LANGFUSE_PROJECT_ID=<your-langfuse-project-id>
```

> **Important:**  
> - API keys live in **your project's** `.env`, not Router's.  
> - At startup, keys are synced to Shield at `{tenant}/api_keys/{provider}` path.  
> - Router resolves keys from Shield. If Shield is down, Router falls back to its own env keys.  
> - Model names without a provider prefix (e.g. `mercury-2`) are resolved by Router's model registry.

---

## Step 3: settings.py — Model & Key Configuration

```python
import environ

env = environ.Env()

# ── ContextUnity Services ────────────────────────────────────────
CONTEXTROUTER_URL = env("CONTEXTROUTER_URL", default="localhost:50050")
CONTEXT_BRAIN_URL = env("CONTEXT_BRAIN_URL", default="localhost:50051")
CU_TENANT_ID = env("CU_TENANT_ID", default="my_project")

# ── AI Model & Credentials (synced to Shield at startup) ─────────
# Router handles Brain, Zero, Shield internally.
CONTEXTROUTER_DEFAULT_MODEL = env("CONTEXTROUTER_DEFAULT_MODEL", default="mercury-2")
CONTEXTROUTER_DEFAULT_MODEL_KEY = env("CONTEXTROUTER_DEFAULT_MODEL_KEY", default="")

# Fallback models (comma-separated):
CONTEXTROUTER_FALLBACK_MODELS = env("CONTEXTROUTER_FALLBACK_MODELS", default="")
CONTEXTROUTER_FALLBACK_MODELS_KEYS = env("CONTEXTROUTER_FALLBACK_MODELS_KEYS", default="")

# Per-node overrides (for multi-node graphs):
CONTEXTROUTER_PLANNER_MODEL = env("CONTEXTROUTER_PLANNER_MODEL", default="")
CONTEXTROUTER_PLANNER_MODEL_KEY = env("CONTEXTROUTER_PLANNER_MODEL_KEY", default="")
CONTEXTROUTER_VERIFIER_MODEL = env("CONTEXTROUTER_VERIFIER_MODEL", default="")
CONTEXTROUTER_VERIFIER_MODEL_KEY = env("CONTEXTROUTER_VERIFIER_MODEL_KEY", default="")
CONTEXTROUTER_VISUALIZER_MODEL = env("CONTEXTROUTER_VISUALIZER_MODEL", default="")
CONTEXTROUTER_VISUALIZER_MODEL_KEY = env("CONTEXTROUTER_VISUALIZER_MODEL_KEY", default="")
```

---

## Step 4: Router Registration + Shield Key Sync (apps.py)

Register your tools and graph on Django startup, then auto-sync API keys to Shield:

```python
import threading
import time

import environ
from contextcore import get_context_unit_logger
from django.apps import AppConfig

logger = get_context_unit_logger(__name__)


class ChatConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "chat"

    def ready(self):
        """Register tools with ContextRouter on startup."""
        from django.conf import settings

        env = environ.Env()

        is_gunicorn = "gunicorn" in env("SERVER_SOFTWARE", default="")
        is_dev_child = env("RUN_MAIN", default="") == "true"
        if not is_gunicorn and not is_dev_child:
            return

        router_url = getattr(settings, "CONTEXTROUTER_URL", "")
        if not router_url:
            logger.info("CONTEXTROUTER_URL not set — skipping registration")
            return

        thread = threading.Thread(target=self._register, daemon=True)
        thread.start()

    def _register(self):
        from django.conf import settings

        router_url = settings.CONTEXTROUTER_URL
        project_id = getattr(settings, "CU_TENANT_ID", "my_project")

        try:
            from contextcore import ContextUnit, context_unit_pb2, router_pb2_grpc
            from contextcore.grpc_utils import create_channel_sync
            from contextcore.sdk.models import SecurityScopes
            from contextcore.token_utils import create_grpc_metadata_with_token
            from contextcore.tokens import ContextToken
        except ImportError:
            logger.warning("contextcore not installed — run: uv sync --extra ai")
            return

        from .prompts import DB_SCHEMA, SYSTEM_PROMPT

        # ── Model config from settings ──
        model_key = getattr(settings, "CONTEXTROUTER_DEFAULT_MODEL", "mercury-2")
        fb_models_str = getattr(settings, "CONTEXTROUTER_FALLBACK_MODELS", "")
        fallback_models = [m.strip() for m in fb_models_str.split(",") if m.strip()]

        # Per-node model overrides
        node_models = {}
        for node in ("planner", "verifier", "visualizer"):
            m = getattr(settings, f"CONTEXTROUTER_{node.upper()}_MODEL", "")
            if m:
                node_models[f"{node}_model_key"] = m

        # ── Registration payload ──
        graph_config = {
            "planner_prompt": SYSTEM_PROMPT,
            "tool_bindings": ["execute_my_sql"],
            "max_retries": 2,
            "model_key": model_key,
            "fallback_keys": fallback_models,
        }
        if node_models:
            graph_config.update(node_models)

        payload = {
            "project_id": project_id,
            "model_key": model_key,
            "fallback_keys": fallback_models,
            "tools": [
                {
                    "name": "execute_my_sql",
                    "type": "sql",
                    "description": "Execute read-only SQL against project database.",
                    "config": {
                        "project_id": project_id,
                        "schema_description": DB_SCHEMA,
                        "read_only": True,
                        "max_rows": 500,
                        "statement_timeout_ms": 5000,
                    },
                }
            ],
            "graph": {
                "name": project_id,
                "template": "sql_analytics",
                "config": graph_config,
            },
        }

        def do_register():
            token = ContextToken(
                token_id=f"{project_id}-service",
                permissions=(
                    "tools:register",
                    f"tools:register:{project_id}",
                ),
                allowed_tenants=(project_id,),
                exp_unix=time.time() + 300,
            )
            metadata = create_grpc_metadata_with_token(token)

            channel = create_channel_sync(router_url)
            try:
                stub = router_pb2_grpc.RouterServiceStub(channel)
                unit = ContextUnit(
                    payload=payload,
                    provenance=[f"{project_id}:register_tools"],
                    security=SecurityScopes(write=[f"tools:register:{project_id}"]),
                )
                pb = unit.to_protobuf(context_unit_pb2)
                response = stub.RegisterTools(
                    pb, metadata=metadata, wait_for_ready=True, timeout=15
                )

                result = dict(response.payload)
                secret = str(result.get("stream_secret", ""))
                shield_url = str(result.get("shield_url", ""))

                logger.info(
                    "Registered with Router | shield=%s",
                    shield_url or "none",
                )

                # ── Auto-sync API keys to Shield ──
                _sync_keys_to_shield(
                    project_id=project_id,
                    model_key=model_key,
                    fallback_models=fallback_models,
                    fb_models_str=fb_models_str,
                    shield_url=shield_url,
                )

                return secret, shield_url
            finally:
                channel.close()

        logger.info("Registering with Router at %s...", router_url)
        try:
            stream_secret, shield_url = do_register()
        except Exception as e:
            logger.error("Registration failed: %s", e)
            return

        if not stream_secret:
            logger.warning("No stream_secret returned — stream auth will fail.")


def _sync_keys_to_shield(
    *,
    project_id: str,
    model_key: str,
    fallback_models: list[str],
    fb_models_str: str,
    shield_url: str,
):
    """Auto-sync API keys from project settings to ContextShield.

    Keys are stored at `{tenant}/api_keys/{provider}` path.
    Router resolves them at runtime via shield_get_secret().

    If Shield is not available, Router falls back to its own env keys.
    """
    from django.conf import settings

    try:
        from contextcore import ContextUnit, context_unit_pb2, shield_pb2_grpc
        from contextcore.grpc_utils import create_channel_sync
        from contextcore.sdk.models import SecurityScopes
        from contextcore.token_utils import create_grpc_metadata_with_token
        from contextcore.tokens import mint_service_token
    except ImportError:
        return

    keys_to_sync: list[tuple[str, str]] = []

    # Default model
    default_key = getattr(settings, "CONTEXTROUTER_DEFAULT_MODEL_KEY", "")
    if default_key:
        keys_to_sync.append((model_key, default_key))

    # Fallback models
    fb_keys_str = getattr(settings, "CONTEXTROUTER_FALLBACK_MODELS_KEYS", "")
    if fb_models_str and fb_keys_str:
        fb_keys = [k.strip() for k in fb_keys_str.split(",") if k.strip()]
        for i, fm in enumerate(fallback_models):
            if i < len(fb_keys):
                keys_to_sync.append((fm, fb_keys[i]))

    # Per-node models
    for node in ("PLANNER", "VERIFIER", "VISUALIZER"):
        m = getattr(settings, f"CONTEXTROUTER_{node}_MODEL", "")
        k = getattr(settings, f"CONTEXTROUTER_{node}_MODEL_KEY", "")
        if m and k:
            keys_to_sync.append((m, k))

    if not keys_to_sync or not shield_url:
        return

    shield_token = mint_service_token(
        f"{project_id}-shield-sync",
        permissions=("shield:put_secret", "shield:secrets:write"),
    )
    shield_metadata = create_grpc_metadata_with_token(shield_token)

    shield_channel = create_channel_sync(shield_url)
    try:
        shield_stub = shield_pb2_grpc.ShieldServiceStub(shield_channel)
        synced_providers: set[str] = set()

        for model_name, api_key in keys_to_sync:
            provider = model_name.split("/")[0] if "/" in model_name else model_name
            if provider in synced_providers:
                continue
            shield_path = f"{project_id}/api_keys/{provider}"
            try:
                unit = ContextUnit(
                    payload={
                        "path": shield_path,
                        "value": api_key,
                        "tenant_id": project_id,
                        "created_by": f"{project_id}:app_ready",
                        "tags": {"type": "llm_api_key", "provider": provider},
                    },
                    provenance=[f"{project_id}:sync_api_to_shield"],
                    security=SecurityScopes(write=["secrets:write"]),
                )
                shield_stub.PutSecret(
                    unit.to_protobuf(context_unit_pb2), metadata=shield_metadata
                )
                synced_providers.add(provider)
                logger.info("Auto-synced API key to Shield: %s", shield_path)
            except Exception as e:
                logger.warning("Failed to sync key for %s: %s", provider, e)
    except Exception as e:
        logger.warning("Failed to auto-sync API keys to Shield: %s", e)
    finally:
        shield_channel.close()
```

---

## Step 5: Dispatch User Messages (views.py)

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
        # model_key from registration — Router resolves via graph config
        # API key resolved from Shield at runtime (no keys in payload!)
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

## Step 6: Prompts File (prompts.py)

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

## Step 7: Brain SDK Integration (brain.py)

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

## Step 8: mise.toml (Task Runner)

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

## API Key Resolution Chain

Router resolves API keys in this order:

| Priority | Source | When |
|----------|--------|------|
| **1** | Shield: `{tenant}/api_keys/{provider}` | Project synced keys at startup |
| **2** | Provider env: `config.{provider}.api_key` | Router's own `.env` (global fallback) |

This means:
- **With Shield running**: Full tenant isolation. Every project has its own keys.
- **Without Shield**: All projects share Router's env keys. Fine for dev or single-project setups.
- **Mixed**: Some providers from Shield, others from Router env.

### Provider Name Resolution

Model key → provider mapping:

| Model Key | Provider | Shield Path |
|-----------|----------|-------------|
| `mercury-2` | `mercury-2` | `{tenant}/api_keys/mercury-2` |
| `inception/mercury-2` | `inception` | `{tenant}/api_keys/inception` |
| `openai/gpt-5-mini` | `openai` | `{tenant}/api_keys/openai` |
| `vertex/gemini-2.5-flash` | `vertex` | `{tenant}/api_keys/vertex` |
| `anthropic/claude-sonnet-4` | `anthropic` | `{tenant}/api_keys/anthropic` |

---

## Token Permissions Reference

| Operation | Required Permissions | When |
|---|---|---|
| Register tools | `tools:register:{tenant}` | Django startup (apps.py) |
| Dispatch (execute AI) | `dispatcher:execute`, `tool:execute_my_sql`, `brain:read` | Per-request (views.py) |
| Shield key sync | `shield:put_secret`, `shield:secrets:write` | Django startup (Shield sync) |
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
| `OPENAI_API_KEY` in Router's `.env` for project use | API keys go in **project's** `.env` — synced to Shield |
| `rlm_api_key` / `api_key` in gRPC payload | **Never pass keys in payloads.** Router resolves from Shield |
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
| One `API_KEY` setting for all models | Use per-provider keys: `DEFAULT_MODEL_KEY`, per-node keys |

---

## Testing Checklist

- [ ] `uv sync --extra ai` installs contextcore without errors
- [ ] Router registration logs `Registered with Router` on startup
- [ ] Shield key sync logs `Auto-synced API key to Shield: {tenant}/api_keys/{provider}`
- [ ] Dispatch returns tool-executed results (not raw SQL text)
- [ ] `model_key` appears in Router logs (not API key)
- [ ] `MessageToDict` used for response parsing
- [ ] Token permissions match required operations
- [ ] `CONTEXTROUTER_URL` and `CONTEXT_BRAIN_URL` in example.env
- [ ] `CONTEXTROUTER_DEFAULT_MODEL` and `CONTEXTROUTER_DEFAULT_MODEL_KEY` in example.env
- [ ] No API keys in gRPC payloads — all via Shield
- [ ] `LANGFUSE_ENABLED` and `LANGFUSE_PROJECT_ID` in example.env
- [ ] `langfuse_enabled` passed in request metadata (or Langfuse tracing will be off)
- [ ] Without Shield: Router falls back to its own env keys (test by stopping Shield)
