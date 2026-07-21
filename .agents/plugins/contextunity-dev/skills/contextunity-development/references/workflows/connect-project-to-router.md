---
description: How to connect a new or existing project to ContextRouter (Consumer or Provider mode)
---

# Connect Project to ContextRouter

This workflow describes how to connect a Python project to **ContextRouter**, the central orchestration engine of ContextUnity. Based on the `contextunity/v1alpha8` manifest-driven architecture.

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
│ bootstrap_django()                             │ ContextZero       │ (PII)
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

> **Manifest schema version: `contextunity/v1alpha8`.**

`router.graph` is a **map** of `<graph_id>` → `RouterGraph` definition. Each graph must define **exactly one** source:
- **inline** — explicit `nodes` + `edges`
- **template** — `template: yaml:<template_name>` with optional `overrides`
- **builtin** — platform-owned graph (e.g. `dispatcher`)

```yaml
apiVersion: "contextunity/v1alpha8"
kind: "ContextUnityProject"

project:
  id: "my-project"
  name: "My Project"
  allowed_tenants: ["my-project"]

services:
  router: { enabled: true }
  shield: { enabled: false } # Set true to put secrets in Shield

router:
  default_graph: "my-project"
  graph:
    my-project:
      nodes:
        - name: "planner"
          type: "llm"
          model: "openai/gpt-5-mini"
          model_secret_ref: "MY_PLANNER_KEY"
          prompt_ref: "src/chat/prompts.py::PLANNER_PROMPT"
          pii_masking: true

        - name: "tool_execution"
          type: "tool"
          tool_binding: "federated:my_sql_tool"

      edges:
        - from: "planner"
          to: "tool_execution"

  policy:
    models:
      llm:
        default: "openai/gpt-5-mini"
    langfuse:
      tracing_enabled: false
```

### Template-based graphs

For standard pipelines, use a built-in template with optional per-node overrides:

```yaml
router:
  graph:
    analytics:
      template: "yaml:retrieval_augmented"
      overrides:
        generate:
          config:
            model: "openai/gpt-5-mini"
```

### Multi-graph registration

Projects can register multiple graphs. Each is compiled and cached independently:

```yaml
router:
  default_graph: "main"
  graph:
    main:
      template: "yaml:retrieval_augmented"
    gardener:
      template: "yaml:gardener"
      overrides:
        classify:
          config:
            model: "vertex/gemini-2.5-flash"
```

Tool binding source is determined by node type:
- `type: platform` — internal Router capability; use the registered platform binding such as `router_classify` or `brain_search`. `platform:<tool_name>` is accepted but not required.
- `type: tool` — consumer-project execution via BiDi; `tool_binding` must use `federated:<tool_name>`.

Node types:
- `llm` — one direct model call, no tool-calling loop
- `agent` — model call with an explicit `tools` or `toolkits` allowlist
- `tool` — deterministic execution of one `tool_binding`
- `embeddings` — embeddings model call

## 4. Initialization (Bootstrap)

Instead of manual gRPC scripting, use the high-level bootstrap wrappers on application boot.

### Django projects — `bootstrap_django()`

```python
# chat/apps.py — single entry point
from django.apps import AppConfig

class ChatConfig(AppConfig):
    name = "chat"
    def ready(self):
        import chat.tools  # Loads @federated_tool definitions
        from contextunity.core.sdk.bootstrap import bootstrap_django

        bootstrap_django()
```

### Standalone services — `bootstrap_standalone()`

```python
# __main__.py
import asyncio
from contextunity.core.sdk.bootstrap import bootstrap_standalone

def main():
    import myproject.tools  # triggers @federated_tool registration
    bootstrap_standalone()
    asyncio.run(run_bot())
```

Both wrappers accept optional kwargs:
- `prompts` — prompt map (full-ref or short-key notation)
- `manifest_path` — override manifest location (auto-resolved if empty)

### Low-level API — `register_and_start()`

For full control, use the underlying function directly:

```python
from contextunity.core.sdk.bootstrap.api import register_and_start

register_and_start(
    manifest_path="contextunity.project.yaml",
    prompt_map={
        "src/chat/prompts.py::PLANNER_PROMPT": PLANNER_PROMPT,
    },
    tool_handler=tool_handler,  # or None for auto-wired ToolRegistry
    background=True,
    graceful_fallback=True,
)
```

### What bootstrap does

1. Auto-discovers and reads the manifest YAML
2. Resolves `prompt_ref` directly from referenced Python modules
3. Resolves `model_secret_ref` from env
4. Compiles per-node data into a flat bundle via `ArtifactGenerator`
5. Routes secrets:
   - **Shield ON**: syncs to Shield via gRPC **before** registration. Fails → CRITICAL, abort.
   - **Shield OFF**: inline in bundle + WARNING
6. Sends compiled bundle to Router via `RegisterManifest` gRPC
7. Opens BiDi `ToolExecutorStream` in background daemon thread
8. Identifies `@federated_tool` decorators and routes incoming gRPC calls to them natively

## 5. Acting as a Consumer (Invoking the Graph)

Once running, any part of your code can invoke the graph. The SDK's `SyncRouterClient` will handle secure `ContextToken` generation and tenant scoping automatically.

```python
from contextunity.core.sdk.clients.router import SyncRouterClient

def analyze_data(user_query: str):
    with SyncRouterClient() as client:
        result = client.execute_agent(
            graph_name="my-project",
            payload={"messages": [{"role": "user", "content": user_query}]}
        )
        return result.payload["messages"][-1]["content"]
```

## 6. Defining Federated Tools

The `import chat.tools` line in bootstrap ensures Python evaluates your tool modules, triggering the decorators before the SDK collects them.

```python
# chat/tools.py
from contextunity.core.sdk.tools import federated_tool
from contextunity.core.sdk import FederatedToolCallContext

@federated_tool("my_sql_tool")
async def execute_my_sql(query: str, ctx: FederatedToolCallContext) -> dict:
    """All tools execute within your project process.
    The SDK automatically connects them to the Router via gRPC BiDi stream.
    """
    assert ctx.caller_tenant
    # Your database logic here...
    return {"status": "ok", "rows": []}
```

The `@federated_tool` decorator registers the handler in the project `ToolRegistry`. At `RegisterManifest` time, Router validates that every `type: tool` node with `tool_binding: federated:*` is satisfied by the registered handlers.

## 7. Project Type Architectures

### Type A: Django Web App (like CONTEXTMED)

```
cu-projects/my_project/
├── contextunity.project.yaml   # ← Source of truth for integration
├── src/
│   ├── my_project/             # Django project package
│   ├── chat/                   # AI chat app
│   │   ├── apps.py             # bootstrap_django() here (AppConfig.ready)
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

## 8. Configuration & Packages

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

# ── LLM API Keys (resolved from env or Shield) ─────────
# These env var names must match model_secret_ref in the manifest
MY_PLANNER_KEY=sk-...
```

## Review Checklist for Success
- [ ] Manifest uses `apiVersion: "contextunity/v1alpha8"` (NOT legacy schemas)
- [ ] `router.graph` is a **map** (e.g., `graph: { my-project: { ... } }`)
- [ ] Each graph has exactly one source: inline `nodes`+`edges`, `template`, or `builtin`
- [ ] `router.policy.models` is present with `llm.default` (NOT legacy `ai_model_policy`)
- [ ] Optional: `policy.models.budget_usd` for per-node cost cap
- [ ] Optional: `policy.models.retry` for global retry defaults; `models.llm.retry` for LLM-specific
- [ ] Per-node retry: `node.config.retry` for JSON-output nodes (`retry_on: [response_format, ...]`)
- [ ] No API keys in code (they are pulled from os.environ mapped via `model_secret_ref`)
- [ ] `type: tool` nodes use `tool_binding: federated:<name>`; platform tools use registered bindings
- [ ] `@federated_tool` modules are imported **before** bootstrap runs
- [ ] You do not run the gRPC server yourself (`bootstrap_django`/`bootstrap_standalone` handles everything)
