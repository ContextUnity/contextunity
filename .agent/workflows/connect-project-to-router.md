---
description: How to connect a new or existing project to ContextRouter (Consumer or Provider mode)
---

# Connect Project to ContextRouter

This workflow describes how to connect a Python project to **ContextRouter**, the central orchestration engine of ContextUnity. Based on the modern 2026 manifest-driven architecture.

## Modes of Integration

1.  **Consumer Mode**: Your project sends prompts/queries to Router's configured agents (e.g., using `SyncRouterClient`).
2.  **Provider Mode**: Your project registers **Tools** and a **Graph** via `contextunity.project.yaml` that Router's agents can orchestrate, while the actual tool execution securely happens inside your project process via a native BiDi streaming SDK.

## Prerequisites

```bash
uv add contextunity.core grpcio protobuf
```

For AI/chat extras (optional, brings in the full SDK transport):
```bash
uv add contextunity.core --optional ai
```

## 1. Architecture & Flow

```
┌──────────────────┐     gRPC RegisterManifest   ┌──────────────────┐
│  Your Project    │───────────────────────────→ │ ContextRouter    │ (AI dispatch)
│  (Django / CLI)  │                             │ - graph execution │
│                  │     BiDi ToolExecutorStream │ - tool routing    │
│ ContextCore SDK  │←──────────────────────────→ │                   │
│                  │                             │ ContextBrain      │ (traces)
│ One call:        │                             │ ContextShield     │ (secrets)
│ register_and_start()                           │ ContextZero       │ (PII)
└──────────────────┘                             └──────────────────┘
```

**Key principle**: Your project connects **ONLY** to Router. Router handles Brain, Zero, and Shield internally.

## 2. Environment Variables

Your project must load the standard ContextUnity environment variables into `os.environ`:

```bash
# ── ContextUnity SDK Config ──────────────────────────────────────
CU_PROJECT_SECRET=your_32_byte_base64_secret_here  # REQUIRED: HMAC signing
CU_ROUTER_GRPC_URL=localhost:50050

# Optional depending on manifest activation
CU_SHIELD_GRPC_URL=localhost:50054

# ── LLM API Keys (resolved by SDK from env) ─────────
# Must match model_secret_ref in manifest
MY_PLANNER_KEY=sk-...
```

## 3. The Manifest (contextunity.project.yaml)

Provider Mode requires a manifest. Create `contextunity.project.yaml` in your project root.

> **CRUCIAL UPDATE (March 2026):** Tool bindings now require an explicit capability mode suffix (`:read`, `:schema`, or `:execute`).
> - `:schema`: Binds the tool schema to the LLM prompt (for planner nodes) but cryptographically blocks tool execution.
> - `:execute`: Grants the actual `tool:*` permissions to execute the tool during runtime.

```yaml
apiVersion: "contextunity/v1alpha4"
kind: "ContextUnityProject"

project:
  id: "my-project"
  name: "My Project"
  tenant: "my-project"

services:
  router: { enabled: true }
  shield: { enabled: false } # Set true to put secrets in Shield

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
        tool_binding: "my_sql_tool:schema"  # SCHEMA ONLY (Principle of least privilege)

      - name: "tool_execution"
        type: "tool"
        tool_binding: "my_sql_tool:execute" # EXECUTE CAPABILITY

  tools:
    - name: "my_sql_tool"
      type: "sql"
      execution: "federated"
      config:
        read_only: true
        max_rows: 500
        statement_timeout_ms: 5000
        schema_description_ref: "src/chat/prompts.py::DB_SCHEMA"
```

## 4. Initialization (The `register_and_start` call)

Instead of manual generic gRPC scripting, invoke `register_and_start()` on application boot (e.g., in Django's `AppConfig.ready`, or near `if __name__ == "__main__":`).

```python
import os
from contextunity.core.sdk.config import ProjectBootstrapConfig
from contextunity.core.sdk.bootstrap import register_and_start
from contextunity.core.sdk import FederatedToolCallContext
from .prompts import DB_SCHEMA, PLANNER_PROMPT

def tool_handler(tool_name: str, args: dict, auth_context: FederatedToolCallContext) -> dict:
    """Project-side dispatcher for federated tools."""
    if tool_name == "my_sql_tool":
        sql = args.get("sql", "")
        return execute_safe_query(sql) # Your implementation
    raise ValueError(f"Unknown tool: {tool_name}")

def boot_agent():
    # Parse env and validate URLs
    config = ProjectBootstrapConfig.from_env(
        router_url=os.environ.get("CU_ROUTER_GRPC_URL"),
        manifest_path="contextunity.project.yaml"
    )
    
    # 1. SDK resolves all prompts & secrets
    # 2. Compiles bundle
    # 3. Dispatches RegisterManifest gRPC
    # 4. Opens a background Thread for the BiDi stream 
    register_and_start(
        manifest_path=config.manifest_path,
        prompt_map={
            "src/chat/prompts.py::PLANNER_PROMPT": PLANNER_PROMPT,
            "src/chat/prompts.py::DB_SCHEMA": DB_SCHEMA,
        },
        tool_handler=tool_handler,
    )
```

## 5. Acting as a Consumer (Invoking the Graph)

Once running, any part of your code can invoke the graph. The SDK's `SyncRouterClient` will handle secure `ContextToken` generation and tenant scoping automatically.

```python
from contextunity.core.sdk.clients.router import SyncRouterClient

def analyze_data(user_query: str):
    with SyncRouterClient() as client:
        # Calls the 'my-project' graph we registered via manifest
        result = client.execute_agent(
            graph_name="my-project",
            payload={"messages": [{"role": "user", "content": user_query}]}
        )
        return result.payload["messages"][-1]["content"]
```

## 6. Project Type Architectures

### Type A: Django Web App (like CONTEXTMED)

```
cu-projects/my_project/
├── contextunity.project.yaml   # ← Source of truth for integration
├── src/
│   ├── my_project/             # Django project package
│   ├── chat/                   # AI chat app
│   │   ├── apps.py             # register_and_start() here (AppConfig.ready)
│   │   ├── views.py            # Dispatch endpoint
│   │   └── tools.py            # @federated_tool definitions
│   └── manage.py
├── pyproject.toml
└── example.env
```

### Type B: Standalone Agent (CLI / Temporal worker)

```
cu-projects/my_agent/
├── contextunity.project.yaml
├── src/my_agent/
│   ├── __init__.py
│   ├── __main__.py           # bootstrap_standalone() in main()
│   └── tools.py              # @federated_tool definitions
├── pyproject.toml
└── example.env
```

## 7. Configuration & Packages

### pyproject.toml
```toml
[project]
name = "my_project"
dependencies = [
    # your dependencies
]

[project.optional-dependencies]
ai = [
    "contextunity.core",    # ContextUnity kernel — gRPC stubs + SDK
]

[tool.uv.sources]
# Local monorepo linking for development
contextunity.core = { path = "../../contextunity/packages/core", editable = true }
```

### example.env
```bash
# ── ContextUnity SDK Config ──────────────────────────────────────
CU_PROJECT_SECRET=your_32_byte_base64_secret_here
CU_ROUTER_GRPC_URL=localhost:50050
CU_SHIELD_GRPC_URL=localhost:50054
CU_BRAIN_GRPC_URL=localhost:50051

# ── LLM API Keys (resolved from env → Shield or inline) ─────────
# These env var names must match model_secret_ref in the manifest
MY_PLANNER_KEY=sk-...
```

## What register_and_start() Does

1. Accepts `ProjectBootstrapConfig` (validated env config).
2. Validates service URLs: if manifest says `shield: enabled: true` → `shield_url` required
3. Reads `contextunity.project.yaml`
4. Resolves `prompt_ref` automatically by parsing module paths (e.g. `src/chat/prompts.py::PLANNER`)
5. Resolves `model_secret_ref` via `config.resolve_secrets(manifest)` — validated, not raw os.getenv
6. Compiles bundle via `ArtifactGenerator` (manifest → flat dict, no env access)
7. Routes secrets:
   - **Shield ON**: syncs to Shield via gRPC **before** registration. Fails → CRITICAL, abort.
   - **Shield OFF**: inline in bundle + WARNING
8. Sends compiled bundle to Router via `RegisterManifest` gRPC
9. Opens BiDi `ToolExecutorStream` in background daemon thread
10. Identifies `@federated_tool` decorators and routes incoming gRPC calls to them natively.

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

## Review Checklist for Success
- [ ] No API keys in code (they are pulled from os.environ mapped internally via `model_secret_ref`).
- [ ] LLM planner nodes only get `:schema` visibility for federated DB tools.
- [ ] You do not run the gRPC server yourself (`register_and_start` handles the execution stream over an outbound mTLS tunnel natively).
