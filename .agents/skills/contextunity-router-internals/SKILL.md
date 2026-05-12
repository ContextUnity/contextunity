---
name: contextunity-router-internals
description: Manage contextunity.router agents (LangGraph) and RAG pipeline.
---

# Router Operations Skill

Use this skill to manage reasoning agents, LLM routing, RAG pipeline, and plugin system.

## Architecture

```
services/router/src/contextunity.router/
├── cortex/
│   ├── graphs/
│   │   ├── dispatcher.py          # Central graph router
│   │   ├── dispatcher_agent/      # Dispatcher agent implementation
│   │   ├── rag_retrieval/         # RAG pipeline (3 modules)
│   │   ├── commerce/
│   │   │   ├── gardener/          # Taxonomy classification
│   │   │   └── matcher/           # Product linking (RLM)
│   │   ├── news_engine/           # Multi-stage news curation
│   │   │   ├── harvest/           # Discovery (Perplexity Sonar)
│   │   │   ├── archivist/         # Content validation
│   │   │   ├── showrunner/        # Editorial planning
│   │   │   └── agents/            # Generation (parallel)
│   │   ├── analytics/             # Data analytics graphs
│   │   ├── sql_analytics/         # SQL-based analytics
│   │   └── self_healing/          # Auto-recovery graphs
│   ├── runners/                   # Graph entry points
│   └── services/graph/            # GraphService (modular)
│
├── modules/
│   ├── models/                    # LLM registry + providers
│   │   ├── base.py                # BaseModel → BaseLLM hierarchy + retry loop
│   │   ├── types.py               # ModelRequest, ModelType, error types
│   │   ├── registry/              # ModelRegistry, FallbackModel (budget_usd)
│   │   └── llm/                   # 12 providers: openai, anthropic, vertex, groq, perplexity, rlm, ...
│   ├── retrieval/rag/             # RAG pipeline (3 modules)
│   ├── providers/storage/         # BrainProvider
│   └── tools/                     # Tool registry
│       ├── security_tools.py      # 6 Shield tools (auto-discovered)
│       ├── privacy_tools.py       # 6 Zero tools (auto-discovered)
│       └── brain_memory_tools.py  # 4 Brain memory tools
│
├── service/                       # gRPC service layer (mixin-based)
│   ├── dispatcher_service.py      # DispatcherService (composes mixins)
│   ├── server.py                  # gRPC server setup
│   ├── payloads.py                # Request/response payloads
│   ├── helpers.py                 # Service helpers (parse_unit, etc.)
│   ├── security.py                # validate_dispatcher_access, token checks
│   ├── decorators.py              # @require_security, @log_rpc, @handle_errors
│   ├── tool_factory.py            # Dynamic tool creation
│   └── mixins/                    # Service decomposition
│       ├── execution.py           # ExecuteDispatcher, StreamDispatcher, ExecuteAgent
│       ├── registration.py        # RegisterTools, UnregisterTools, ListTools
│       └── persistence.py         # SaveState, LoadState, ListSessions
│
├── api/                           # REST/HTTP API layer
│   └── dispatcher.py              # FastAPI endpoints (invoke, stream, health)
│
├── core/                          # Configuration and infrastructure
│   ├── config/                    # RouterConfig
│   ├── plugins.py                 # Plugin manifest, context, loading
│   ├── agent_config_cache.py      # AgentConfigCache (from contextunity.view, TTL 5min)
│   └── tokens.py                  # Token utilities
│
└── cli/                           # CLI commands
    └── commands/                  # CLI subcommands
```

## Federated Toolkits (v2)

Federated Toolkits (defined in `contextunity.core.sdk.toolkit`) are the foundational pattern for implementing external tools in client projects.

### How they work:
1. Projects create classes inheriting from `FederatedToolkit` and use the `@tool` decorator.
2. `stateful=True` creates a singleton instantiation per session (e.g. reused DB connection).
3. The context (`FederatedToolCallContext`) is bound dynamically via `self.ctx` on every invocation.
4. Bound methods are resolved by `ContextRouter` over BiDi streams securely.

**Configuration in Manifest (`contextunity.project.yaml`):**
```yaml
router:
  toolkits:
    - name: MyToolkit
      exclude: ["unsafe_tool"]
      overrides:
        run_query:
          timeout: 120
```

## Model Registry (MANDATORY)

All LLM usage in `cortex/graphs/` MUST go through `model_registry`:

```python
from contextunity.router.modules.models import model_registry
from contextunity.router.core import get_core_config

config = get_core_config()

# Configuration-driven (preferred)
model = model_registry.get_llm_with_fallback(
    key=config.models.default_llm,
    fallback_keys=config.models.fallback_llms,
    strategy="fallback",
    config=config,
)

# Specific provider (when needed)
model = model_registry.create_llm("perplexity/sonar", config=config)
```

**FORBIDDEN in cortex/graphs/**:
- Direct model instantiation (`OpenAILLM(...)`)
- Provider-specific imports (`from ...llm.openai import OpenAILLM`)
- Hardcoded API key checks

## Graph Registration & Model Injection Pattern

To ensure graphs and models cannot be incorrectly registered, **ALL** graphs must follow the **Factory + Strict Config** pattern. Models and configuration are injected at the *graph compilation step*, never hardcoded inside nodes.

### 1. Strict Configuration (Pydantic)
Do not pass raw dictionaries to graphs. Use a Pydantic `BaseModel` to strictly validate the configuration (e.g. valid provider prefix). This makes it **impossible** to start the router with an improperly configured graph.

```python
from pydantic import BaseModel, Field

class GraphConfig(BaseModel):
    model_key: str = Field(pattern=r"^(openai|anthropic|vertex|perplexity|groq)/.+")
    reasoning_effort: str = "none"
    fallback_keys: list[str] = Field(default_factory=list)
```

### 2. Node Factories (Closures)
Nodes must be created via factory functions `make_*()` so that the model config is "baked into" the node function without mutating the node signature (which must remain `def node(state): ...`).

```python
def make_normalize(model_key: str, reasoning_effort: str):
    async def normalize(state: GraphState) -> dict:
        # Create LLM via registry using the injected config
        model = model_registry.create_llm(model_key)
        # ... logic ...
        return {"updated_state": ...}
    return normalize
```

### 3. Graph Compilation
The graph builder accepts the validated `GraphConfig`, instantiates the node closures, and compiles the graph:

```python
def build_my_graph(config: GraphConfig):
    # Fails fast here if the config was invalid
    
    node_a = make_node_a(model_key=config.model_key)
    
    graph = StateGraph(MyState)
    graph.add_node("node_a", node_a)
    # ... edges ...
    return graph.compile()
```

## Plugin System

Manifest-based plugin system in `core/plugins.py`. Plugins extend Router capabilities (tools, providers, connectors, transformers) **without modifying core code**.

**Plugins define what the Router _can do_. Manifests define what graphs _to run_.** Zero overlap.

```
plugins/my-plugin/
├── plugin.yaml    # Manifest (name, version, capabilities)
└── plugin.py      # Entry point: on_load(ctx: PluginContext)
```

### Loading lifecycle
1. Router scans `[plugins].paths` dirs from `settings.toml`
2. Validates `plugin.yaml` via Pydantic (`PluginManifest`)
3. Checks version compatibility (`requires`)
4. Creates `PluginContext` scoped to declared `capabilities`
5. Imports `entry_point`, calls `on_load(ctx)`

### PluginContext API (capability-gated)
| Capability | Method | Registers |
|:-----------|:-------|:----------|
| `tools` | `ctx.register_tool(instance)` | LLM function-calling tools |
| `providers` | `ctx.register_provider(name, cls)` | LLM provider backends |
| `connectors` | `ctx.register_connector(name, cls)` | Data source adapters |
| `transformers` | `ctx.register_transformer(name, cls)` | Processing stages |
| `graphs` | `ctx.register_graph(name, builder)` | Graph state machines |

Calling a method without the matching capability → `PermissionError`.

### Key functions
- `load_plugin(path)` — load single plugin, returns `PluginContext`
- `load_manifest(path)` — parse and validate `plugin.yaml`
- `get_loaded_plugins()` — dict of all loaded plugins
- `reset_plugins()` — clear registry (for testing)
- `scan(path)` — discover all plugins in a directory (via `core/registry.py`)

Full documentation: [Plugin System docs](../../docs/website/src/content/docs/router/yaml-plugins.md)

## Security & Privacy Integration

### SecureTool (Mandatory)

Every tool in Router is wrapped in `SecureTool` — enforced at registration time:

- `required_permission`: auto-generated as `tool:{name}` (e.g., `tool:execute_acme_sql`)
- `bound_tenant`: tool only executes for its owning project (set from `project_id`)
- `_enforce_permission()` runs on **every** `_run()` / `_arun()` call
- `admin:all` permission bypasses tenant isolation (god-mode for dashboard)
- Fail-closed: no token → `PermissionError`, `ImportError` → `PermissionError`

### Three-Layer Registration Security

When security is enabled, `RegisterTools` enforces three layers sequentially:

| Layer | Check | Implementation |
|-------|-------|---------------|
| **A** | `project_id ∈ token.allowed_tenants` | Token tenant binding |
| **B** | `tools:register:{project_id}` permission | `has_registration_access()` |
| **C** | Redis project ownership record | `verify_project_owner()` |

`DeregisterTools` also enforces Layers A+B and cleans up `_stream_secrets`.

### Stream Authentication

- `RegisterTools` generates a per-registration, one-time `stream_secret`
- Secret stored in-memory (`_stream_secrets` dict) — consumed on first stream connect
- Reconnect requires re-registration → fresh secret (automatic rotation)
- Fail-closed: no stored secret → reject stream

### Environment-Aware Security Checks

- `config.security.environment` (from `CU_ROUTER_ENVIRONMENT` / `ENVIRONMENT`)
- Production/staging → `logger.critical()` when security disabled
- Development → `logger.warning()` (acceptable for local dev)

### Shield & Zero Tools
- **Shield pre-LLM guard**: `dispatcher_service.py` calls `self._guard.check_input()` before every LLM call
- **Shield tools**: `shield_scan`, `policy_check`, `compliance_check`, `audit_log` (auto-registered if contextunity.shield installed)
- **Zero tools**: `anonymize_text`, `deanonymize_text`, `check_pii`, `apply_persona` (auto-registered if contextunity.zero installed)
- **Dual-mode**: local (package import) or gRPC (`CU_SHIELD_GRPC_HOST` / `CU_ZERO_GRPC_HOST`)

### Error Message Hygiene
- HTTP API (`api/dispatcher.py`) returns generic `"Internal server error"` — NEVER `str(e)`
- gRPC errors use sanitized messages; details logged server-side
- `validate_dispatcher_access` is called ONCE per RPC (after payload parsing, with tenant_id)

## Running Router

```bash
cd services/router

# Run as API server
uv run contextunity.router serve --host 0.0.0.0 --port 8000

# Run tests
uv run --package contextunity.router pytest

# Check architecture compliance (no direct model usage in graphs)
uv run pytest tests/ -k "architecture"
```

## Key Config

```bash
CU_ROUTER_DEFAULT_LLM="openai/gpt-5-mini"
CU_ROUTER_FALLBACK_LLMS="anthropic/claude-sonnet-4,vertex/gemini-2.0-flash"
BRAIN_MODE="grpc"
BRAIN_GRPC_HOST="localhost:50051"
```

## Proto Reference

Router RPCs defined in `packages/core/protos/router.proto`.
Key methods: ExecuteDispatcher, StreamDispatcher, InvokeAgent, QueryMemory.

## Reasoning Models (gpt-5, o1, o3) Constraints
Reasoning models require special handling in routing architectures:
```python
is_reasoning_model = any(x in model_name.lower() for x in ["gpt-5", "o1-", "o3-"])

if is_reasoning_model:
    # Use max_completion_tokens (includes reasoning)
    # Temperature must be 1 (cannot customize)
    bind_kwargs = {"max_completion_tokens": 8000}
else:
    bind_kwargs = {"max_tokens": 2000, "temperature": 0.7}
```

## Error Handling for Fallback & Retry
Providers MUST convert SDK errors to proper types so fallback orchestrator and retry loop handle them correctly:
```python
from ..types import (
    ModelQuotaExhaustedError,    # → immediate fallback (no retry)
    ModelRateLimitError,         # → retryable (rate_limit trigger)
    ModelTimeoutError,           # → retryable (timeout trigger)
    ModelResponseFormatError,    # → retryable if opt-in (response_format trigger)
    ModelBudgetExceededError,    # → hard stop (no retry, no fallback)
)

try:
    response = await sdk.generate(...)
except SdkError as e:
    error_str = str(e).lower()
    if "quota" in error_str or "billing" in error_str:
        raise ModelQuotaExhaustedError(str(e), provider_info=provider_info)
    if "rate" in error_str or "too many requests" in error_str:
        raise ModelRateLimitError(str(e), provider_info=provider_info)
    raise
```

### Retry vs Fallback flow
```
FallbackModel.generate(request, budget_usd=0.50)
  └── for each candidate:
        ├── model.generate(request, retry_policy=...)
        │     └── BaseLLM retry loop
        │           attempt 1 → fail (retryable?) → backoff
        │           attempt 2 → fail (retryable?) → backoff
        │           attempt 3 → raise (retry exhausted)
        ├── success → track cumulative cost → check budget_usd
        ├── ModelBudgetExceededError → HARD STOP (no fallback)
        ├── catch ModelError → next candidate
        └── all exhausted → ModelExhaustedError
```

## Agent Wrapper Contract
- **Return type**: Node functions MUST return `dict` (partial state update).
- **Async steps**: If calling an async step, you MUST `await` it. Returning a coroutine object will crash LangGraph synchronization.

## Golden Path: Adding a New LLM Provider
1. **Create module**: `modules/models/llm/newprovider.py`
   - Subclass `BaseLLM`, implement `_generate()` and `_stream()`
   - Call `super().__init__(provider="newprovider", model_name=name)` — auto-wires identity, cost estimation, ProviderInfo
   - Convert SDK errors to `ModelRateLimitError`/`ModelQuotaExhaustedError`
2. **⚠️ CRITICAL: Add to BUILTIN_LLMS** in `modules/models/registry.py`:
   ```python
   BUILTIN_LLMS: dict[str, str] = {
       "newprovider/*": "contextrouter.modules.models.llm.newprovider.NewProviderLLM",
   }
   ```
   **Without this, the provider won't be found at runtime!**
3. **Add config**: Create settings in `core/config/sections/`
4. **Disable SDK retries**: Set `max_retries=0` in SDK — `BaseLLM.generate()` handles retries natively.
5. **Add tests**: `tests/unit/test_newprovider_llm.py`

## LLM JSON Parsing Constraint
LLM responses often contain markdown around JSON. Always strip it robustly before parsing:
```python
import re
import json

text = llm_response.text

# Try to find JSON array or object
match = re.search(r'\[\s*\{', text)
if match:
    start = match.start()
    depth = 0
    for i, char in enumerate(text[start:]):
        if char == '[': depth += 1
        elif char == ']': depth -= 1
        if depth == 0:
            json_str = text[start:start+i+1]
            break

    try:
        data = json.loads(json_str)
    except json.JSONDecodeError:
        data = fallback_method()
```
