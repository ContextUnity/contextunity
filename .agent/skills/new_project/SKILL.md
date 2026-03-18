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
2. `ProjectBootstrapConfig.from_env()` validates env (service URLs). `project_id` comes from manifest at bootstrap.
3. On startup, `register_and_start(config=...)` reads the manifest, resolves secrets,
   validates service URLs, sends `RegisterManifest` gRPC to Router, opens BiDi stream
4. Secret flow depends on Shield mode:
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

### Type A: Django Web App (like NSZU)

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
│   ├── __main__.py           # register_and_start() in main()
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
    mode: "template"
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
        tool_binding: "my_sql_tool"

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
      executor_id: "my-project-executor"
      entrypoint: "chat.tools.execute_safe_query"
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

## Step 4: apps.py — One SDK Call

> **Django-specific guard**: Django's `runserver` calls `ready()` twice (parent + autoreload child).
> Gunicorn runs `ready()` per worker. The guard below prevents duplicate registration.
> This is Django framework logic — it stays in the project, not in the SDK.

```python
import environ
from contextcore import get_context_unit_logger
from django.apps import AppConfig

logger = get_context_unit_logger(__name__)


class ChatConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "chat"

    def ready(self):
        from django.conf import settings

        env = environ.Env()

        # ── Django-specific guard ──
        # Dev: only in autoreload child. Gunicorn: single-worker lock.
        is_gunicorn = "gunicorn" in env("SERVER_SOFTWARE", default="")
        is_dev_child = env("RUN_MAIN", default="") == "true"
        if not is_gunicorn and not is_dev_child:
            return

        if is_gunicorn:
            import fcntl
            lock_path = "/tmp/.cu_register.lock"
            try:
                self._lock_fd = open(lock_path, "w")
                fcntl.flock(self._lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return

        # ── Build validated SDK config ──
        from contextcore.sdk.config import ProjectBootstrapConfig

        config = ProjectBootstrapConfig.from_env(
            # Standard env: CONTEXTROUTER_GRPC_URL. Override if Django uses different name.
            router_url=getattr(settings, "CONTEXTROUTER_GRPC_URL", "") or getattr(settings, "CONTEXTROUTER_URL", ""),
            manifest_path=str(settings.BASE_DIR.parent / "contextunity.project.yaml"),
        )

        if not config.router_url:
            return

        # ── Resolve prompts from project code ──
        from .prompts import DB_SCHEMA, PLANNER_PROMPT, VERIFIER_PROMPT

        # ── Project-side tool handler ──
        # The SDK stream is pure transport — it calls this handler for every
        # tool execution request from Router. The project owns the executor.
        from contextcore.sdk import FederatedToolCallContext
        from .tools import execute_safe_query

        def tool_handler(tool_name: str, args: dict, auth_context: FederatedToolCallContext) -> dict:
            assert auth_context.caller_tenant
            sql = args.get("sql", "")
            return execute_safe_query(sql)

        # ── One SDK call: config → manifest → register → stream ──
        from contextcore.sdk.bootstrap import register_and_start

        register_and_start(
            config=config,
            prompt_map={
                "src/chat/prompts.py::PLANNER_PROMPT": PLANNER_PROMPT,
                "src/chat/prompts.py::VERIFIER_PROMPT": VERIFIER_PROMPT,
                "src/chat/prompts.py::DB_SCHEMA": DB_SCHEMA,
            },
            tool_handler=tool_handler,
        )
```

That's it. No gRPC boilerplate, no stream executor, no Shield sync — the SDK handles everything.

---

## Step 5: prompts.py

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

## Step 6: Project-Side Tool Handler

The SDK stream is **pure transport** — it routes execution requests to a handler
that the project provides. The project owns tool logic, security validation, and DB access.

This is the `tool_handler` callback passed to `register_and_start()`.

**Why the tool runs in the project, not in the Router**:
- Router would need the project's `DATABASE_URL` → credentials cross service boundary
- Router would need direct network access to the project's DB → infrastructure coupling
- One Router breach exposes all projects' databases
- Federated execution: **Router decides WHAT**, **project executes WHERE**

```python
# chat/tools.py — project-side SQL executor (lives in project, NOT in SDK)
import re
import time
from django.db import connection

def validate_sql(sql: str) -> str:
    """Validate SQL for safety — project-specific rules."""
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise ValueError("Empty SQL")
    first_word = sql.split()[0].upper()
    if first_word not in ("SELECT", "WITH"):
        raise ValueError(f"Only SELECT/WITH allowed, got: {first_word}")
    # Add project-specific forbidden patterns
    return sql

def execute_safe_query(sql: str) -> dict:
    """Execute validated SQL using Django connection."""
    sql = validate_sql(sql)
    start = time.monotonic()
    with connection.cursor() as cursor:
        cursor.execute("SET search_path = public")
        cursor.execute("SET statement_timeout = %s", [5000])
        cursor.execute(sql)
        columns = [col.name for col in cursor.description]
        rows = cursor.fetchall()
    elapsed = (time.monotonic() - start) * 1000
    return {
        "columns": columns,
        "rows": [dict(zip(columns, row)) for row in rows[:500]],
        "row_count": min(len(rows), 500),
        "elapsed_ms": round(elapsed, 1),
    }
```

---

## What register_and_start() Does

1. Accepts `ProjectBootstrapConfig` (validated env config) or legacy params
2. Validates service URLs: if manifest says `shield: enabled: true` → `shield_url` required
3. Reads `contextunity.project.yaml`
4. Resolves `prompt_ref` values using your `prompt_map`
5. Resolves `model_secret_ref` via `config.resolve_secrets(manifest)` — validated, not raw os.getenv
6. Compiles bundle via `ArtifactGenerator` (manifest → flat dict, no env access)
7. Routes secrets:
   - Shield ON: syncs to Shield via gRPC **before** registration. Fails → CRITICAL, abort.
   - Shield OFF: inline in bundle + WARNING
8. Sends compiled bundle to Router via `RegisterManifest` gRPC
9. Opens BiDi `ToolExecutorStream` in background daemon thread
10. Routes tool execution requests to your `tool_handler` callback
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
