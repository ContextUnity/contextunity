---
name: New ContextUnity Project
description: How to create a new project that uses ContextUnity services correctly
---

# Creating a New ContextUnity Project

This skill guides you through creating a project that integrates with ContextUnity services (Router, Brain, Shield, Zero).

> **Golden reference**: `services/contextcore/src/contextcore/manifest/examples/` — canonical manifest example.

## Architecture Overview

```
┌──────────────────┐     gRPC RegisterManifest   ┌──────────────────┐
│  Your Project    │───────────────────────────→ │ ContextRouter     │ (AI dispatch)
│  (Django / CLI)  │                              │ - graph execution │
│                  │     BiDi ToolExecutorStream  │ - tool routing    │
│ contextcore SDK  │←──────────────────────────→ │                   │
│                  │                              │ ContextBrain      │ (traces + memory)
│ One call:        │                              │ ContextShield     │ (secrets)
│ register_and_start()                            │ ContextZero       │ (PII)
└──────────────────┘                              └──────────────────┘
```

Projects are **consumers** — they use Router for AI orchestration via gRPC.
They live in `~/Projects/cu-projects/<name>/`, **not** inside the monorepo.

### How It Works

1. Project has `contextunity.project.yaml` — declares graph, nodes, tools, secrets
2. The infrastructure operator runs `contextcore admin sync-policy` to read the manifest, extract required tools, and save them to Shield's database via gRPC. (In the future, this will be handled via the ContextView UI).
3. `ProjectBootstrapConfig.from_env()` validates env (service URLs). `project_id` comes from manifest at bootstrap.
4. On startup, `register_and_start(config=...)` reads the manifest, resolves secrets, validates service URLs, sends `RegisterManifest` gRPC to Router, opens BiDi stream. It then receives an Ed25519-signed `SessionToken` from Shield *with* those authorized capabilities.
5. Secret flow depends on Shield mode:
   - **Shield ON** (production): secrets → Shield via gRPC, never in bundle
   - **Shield OFF** (dev/staging): secrets inline in bundle + WARNING
5. Secrets, DSN, and domain logic **never leave the project process**

### Core Package Structure

```
contextcore/
├── manifest/             ← Declarative Layer (no env access)
│   ├── models.py         ← ContextUnityProject Pydantic schema
│   ├── generators.py     ← ArtifactGenerator (manifest → bundle)
│   └── examples/         ← Canonical manifest + docs
│
├── sdk/                  ← Runtime Layer
│   ├── config.py         ← ProjectBootstrapConfig (env → validated config)
│   ├── bootstrap.py      ← register_and_start() entry point
│   ├── stream.py         ← BiDi transport (pure, no tools)
│   ├── router_client.py  ← RouterClient (execute_tool, execute_agent)
│   └── brain/            ← BrainClient (semantic search, traces)
│
└── config.py             ← SharedConfig (service-level config)
```

## Project Types

### Type A: Django Web App (like CONTEXTMED)

```
cu-projects/my_project/
├── contextunity.project.yaml   # ← Source of truth for integration
├── src/
│   ├── my_project/             # Django project package
│   │   ├── settings.py
│   │   ├── urls.py
│   │   └── wsgi.py
│   ├── chat/                   # AI chat app
│   │   ├── apps.py             # register_and_start() — ~30 lines
│   │   ├── views.py            # Dispatch endpoint
│   │   ├── prompts.py          # System prompts + DB schema
│   │   └── templates/chat/
│   ├── core/
│   └── manage.py
├── pyproject.toml
├── example.env
└── uv.lock
```

### Type B: Standalone Agent (CLI / Temporal worker)

```
cu-projects/my_agent/
├── contextunity.project.yaml
├── src/my_agent/
│   ├── __init__.py
│   ├── __main__.py           # bootstrap_standalone() in main()
│   ├── tools.py              # @federated_tool definitions
│   ├── prompts.py
│   └── workflows/
├── pyproject.toml
└── example.env
```

---

## Step 1: contextunity.project.yaml

Copy from `services/contextcore/src/contextcore/manifest/examples/contextunity.project.yaml` and adapt:

```yaml
apiVersion: "contextunity/v1alpha1"
kind: "ContextUnityProject"

project:
  id: "my-project"
  name: "My Project"
  tenant: "my-project"

services:
  router: { enabled: true }
  brain: { enabled: true }     # Traces
  shield: { enabled: true }    # Secret management

router:
  graph:
    id: "my-project"
    template: "sql_analytics"
    nodes:
      - name: "planner"
        type: "llm"
        model: "openai/gpt-5-mini"
        model_secret_ref: "MY_PLANNER_KEY"
        prompt_ref: "src/chat/prompts.py::PLANNER_PROMPT"
        pii_masking: true

      - name: "tool_execution"
        type: "tool"
        tool_binding: "my_sql_tool:execute" # EXECUTION CAPABILITY

      - name: "verifier"
        type: "llm"
        model: "openai/gpt-5-mini"
        model_secret_ref: "MY_VERIFIER_KEY"
        prompt_ref: "src/chat/prompts.py::VERIFIER_PROMPT"
        pii_masking: true

    edges:
      - from: "planner"
        to: "tool_execution"
      - from: "tool_execution"
        to: "verifier"
    config:
      max_retries: 2

  tools:
    - name: "my_sql_tool"
      type: "sql"
      execution: "federated"
      config:
        read_only: true
        max_rows: 500

  policy:
    ai_model_policy:
      default_ai_model: "openai/gpt-5-mini"
    tracing_enabled: true

secrets:
  - owner: "project"
    resolver: "env"
    keys: ["DATABASE_URL"]
```

Key principles:
- Each LLM node carries its own `model`, `model_secret_ref`, `prompt_ref`, `pii_masking`
- Tools bindings MUST have a suffix (`:schema`, `:execute`, or `:read`) to enforce capability isolation.
- Tools with `execution: federated` run in **your** process — DSN never leaves
- `model_secret_ref` declares the env var name, `ProjectBootstrapConfig.resolve_secrets()` validates & resolves

---

## Step 2: pyproject.toml

```toml
[project]
name = "my_project"
version = "0.1.0"
requires-python = ">=3.13"
dependencies = [
    "django>=5.1",
    "psycopg[binary]>=3.2.0",
    "pydantic>=2.6.0",
]

[project.optional-dependencies]
ai = [
    "contextcore",    # ContextUnity kernel — gRPC stubs + SDK
]

[build-system]
requires = ["setuptools>=61.0"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["src"]

[tool.uv.sources]
contextcore = { path = "../../contextunity/services/contextcore", editable = true }
```

Install: `uv sync --extra ai`

---

## Step 3: example.env

```bash
# ── Database ──────────────────────────────────────────────────────
DATABASE_URL=postgres://user:password@localhost:5432/mydb

# ── Django ────────────────────────────────────────────────────────
SECRET_KEY=dev-insecure-key-change-in-production
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1

# ── ContextUnity SDK Config ──────────────────────────────────────
# ProjectBootstrapConfig reads these automatically via from_env()
# project_id comes from manifest (project.id), NOT from env
CU_PROJECT_SECRET=your_32_byte_base64_secret_here  # REQUIRED: HMAC signing
CONTEXTROUTER_GRPC_URL=localhost:50050

# Shield (required when services.shield.enabled: true in manifest)
CONTEXTSHIELD_GRPC_URL=localhost:50054

# Brain (required when services.brain.enabled: true in manifest)
CONTEXTBRAIN_GRPC_URL=localhost:50051

# ── LLM API Keys (resolved from env → Shield or inline) ─────────
# These env var names must match model_secret_ref in the manifest
MY_PLANNER_KEY=sk-...
MY_VERIFIER_KEY=sk-...

# ── Observability ────────────────────────────────────────────────
REDIS_URL=redis://localhost:6379/0
LANGFUSE_PUBLIC_KEY=
LANGFUSE_SECRET_KEY=
```

---

## Step 4: Bootstrapping the Project

The SDK provides ready-made bootstrap helpers that automatically discover your `contextunity.project.yaml` and handle graph registration.

### For Django Projects (Type A)

```python
# chat/apps.py
from django.apps import AppConfig
import sys
import os

class ChatConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "chat"

    def ready(self):
        # 1. Avoid double execution in Django's runserver watcher process
        is_runserver = "runserver" in sys.argv
        is_gunicorn = "gunicorn" in os.environ.get("SERVER_SOFTWARE", "")
        
        if is_gunicorn or (is_runserver and os.environ.get("RUN_MAIN") == "true"):
            # 2. Import your tools module BEFORE bootstrapping so the registry picks them up!
            import chat.tools
            
            # 3. Call the SDK bootstrap helper
            from contextcore.sdk.bootstrap import bootstrap_django
            bootstrap_django()
```

### For Standalone / CLI Projects (Type B)

```python
# src/my_agent/__main__.py
import asyncio
import my_agent.tools  # 1. Triggers @federated_tool registration

from contextcore.sdk.bootstrap import bootstrap_standalone

async def main():
    # 2. Safe, idempotent standalone bootstrap
    bootstrap_standalone()
    
    # 3. Rest of your CLI app...
    print("Agent started...")
    
if __name__ == "__main__":
    asyncio.run(main())
```

That's it. No manual gRPC boilerplate, no `prompt_map` dictionaries — the SDK handles manifest resolution and Graph API deployment automatically.

---

## Step 5: Defining Federated Tools

Tools execute **in your project**, not in the Router. All you need is the `@federated_tool` decorator.

```python
# chat/tools.py (or my_agent/tools.py)
from contextcore.sdk.tools import federated_tool
from contextcore.sdk import FederatedToolCallContext

@federated_tool("my_sql_tool")
async def execute_safe_query(sql: str, ctx: FederatedToolCallContext) -> dict:
    """All tools execute within your project process.
    The SDK automatically connects them to the Router via gRPC BiDi stream.
    """
    assert ctx.caller_tenant
    
    # ... project specific DB logic ...
    return {"status": "ok", "rows": []}
```

## Step 6: Calling Router from the Project (Initiating AI Requests)

When your Django views or background tasks need to start an AI agent, use the SDK's native `SyncRouterClient` or `RouterClient`. It encapsulates all gRPC channel lifecycle, `ContextToken` minting, and ecosystem tracing (Langfuse).

```python
# chat/views.py (or similar inside your project)
from django.http import StreamingHttpResponse
from contextcore.sdk.clients.router import SyncRouterClient
from contextcore.sdk.streaming.heartbeat import stream_with_heartbeat
from django.conf import settings

def chat_send(request):
    messages = [{"role": "user", "content": "Analyze my data"}]
    user_id = str(request.user.id) if request.user.is_authenticated else "anonymous"

    def _grpc_gen():
        # SyncRouterClient automatically mints a Client ContextToken, 
        # secures the gRPC channel, and resolves platform/tenant metadata.
        with SyncRouterClient() as client:
            yield from client.stream_agent(
                graph_name=settings.CU_AGENT_ID,
                payload={"messages": messages},
                metadata={"user_id": user_id}
            )

    def event_stream():
        """Yield SSE chunks for the browser."""
        # stream_with_heartbeat manages blocking gRPC streams and yields None 
        # every 2s to prevent Nginx/browser timeout.
        final_state = None
        
        for item in stream_with_heartbeat(_grpc_gen, timeout=2.0):
            if item is None:
                yield ": heartbeat\\n\\n"
                continue
                
            event_type, event_data, e_metrics = item

            if event_type == "progress":
                yield f"event: status\\ndata: {event_data.get('node')}\\n\\n"
            elif event_type == "result":
                final_state = event_data
            elif event_type == "done":
                # Router sent explicit completion
                break
            elif event_type == "error":
                yield f"data: {{'error': '{event_data}'}}\\n\\n"
                return
                
        # Generator finished successfully, emit final payload
        if final_state:
            yield f"data: {final_state}\\n\\n"

    return StreamingHttpResponse(event_stream(), content_type="text/event-stream")
```

Because `SyncRouterClient` automatically handles AuthBackend resolution (HMAC vs Shield Session Tokens), the `user_id` injection, and the PII processing scope, the SDK client stays perfectly Clean and framework-agnostic.

---

## Step 7: prompts.py

```python
DB_SCHEMA = """
## Tables
- users (id, name, email, created_at)
- orders (id, user_id → users.id, total, status, created_at)
"""

PLANNER_PROMPT = f"""You are a data analyst assistant.
You have access to a PostgreSQL database.

{DB_SCHEMA}

Rules:
1. Use the SQL tool to run queries
2. Return results in a clear format
"""

VERIFIER_PROMPT = """You verify SQL query results for accuracy."""
```

---

## What register_and_start() Does

1. Accepts `ProjectBootstrapConfig` (validated env config) or legacy params
2. Validates service URLs: if manifest says `shield: enabled: true` → `shield_url` required
3. Reads `contextunity.project.yaml`
4. Resolves `prompt_ref` automatically by parsing module paths (e.g. `src/chat/prompts.py::PLANNER`)
5. Resolves `model_secret_ref` via `config.resolve_secrets(manifest)` — validated, not raw os.getenv
6. Compiles bundle via `ArtifactGenerator` (manifest → flat dict, no env access)
7. Routes secrets:
   - Shield ON: syncs to Shield via gRPC **before** registration. Fails → CRITICAL, abort.
   - Shield OFF: inline in bundle + WARNING
8. Sends compiled bundle to Router via `RegisterManifest` gRPC
9. Opens BiDi `ToolExecutorStream` in background daemon thread
10. Routes tool execution requests to the functions decorated with `@federated_tool`
11. Handles reconnection with exponential backoff (5-30s)
12. Heartbeats every 30s to keep stream alive

### Secret Flow

```
                    ┌─────────────────────────┐
                    │ contextunity.project.yaml│
                    │   model_secret_ref:      │
                    │     MY_PLANNER_KEY       │
                    └────────────┬─────────────┘
                                 │
              ProjectBootstrapConfig.resolve_secrets()
              reads os.environ["MY_PLANNER_KEY"] → "sk-..."
                                 │
                    ┌────────────┴─────────────┐
                    │                          │
            Shield ON (prod)           Shield OFF (dev)
                    │                          │
          _put_secrets_to_shield()     bundle["secrets"] = {...}
          gRPC PutSecret to Shield     WARNING in logs
          bundle has NO secrets        Router stores in memory
                    │                          │
           If fails → CRITICAL         ──────────────────────
           abort bootstrap
```

---

## Common Mistakes

| Mistake | Fix |
|---------|-----|
| API keys in gRPC payloads | Use `model_secret_ref` → resolved by `ProjectBootstrapConfig` |
| Raw `os.getenv()` for SDK params | Use `ProjectBootstrapConfig.from_env()` |
| SQL executor in SDK | SDK is pure transport — tool logic lives in **your** project |
| Manual stream_executor.py | Removed — `register_and_start()` handles BiDi lifecycle |
| Missing `tool_handler` | Always pass `tool_handler=` if you have federated tools |
| `dict(response.payload)` | Use `MessageToDict(response.payload)` for nested protobuf |
| Hardcoded project names in Core | Core is project-agnostic — project identity via config/manifest |
| Shield fails silently | Shield ON + sync fail → CRITICAL abort. No silent fallback. |
| Missing ContextShield `project-sync` | The project starts, but receives `PERMISSION_DENIED` logs when attempting to use tools. Solution: The operator must manually run `contextcore admin sync-policy` to authorize the project's new tools. |

---

## Testing Checklist

- [ ] `uv sync --extra ai` installs contextcore
- [ ] `.env` has all required vars: `CU_PROJECT_SECRET`, `CONTEXTROUTER_GRPC_URL`, LLM keys
- [ ] `ProjectBootstrapConfig.from_env()` validates without errors
- [ ] `contextunity.project.yaml` validates: `ContextUnityProject.model_validate(yaml.safe_load(f))`
- [ ] Router logs `Registered | tools=[...] graph=...` on startup
- [ ] BiDi stream logs `Ready (session #1) | tools=[...]`
- [ ] Dispatch returns tool-executed results
- [ ] No API keys in gRPC payloads — all via Shield or inline bundle
- [ ] Reconnection works (stop/start Router)
- [ ] Shield ON: keys visible in Shield, NOT in bundle
- [ ] Shield OFF: WARNING in logs about inline secrets
