# ContextRouter — Agent Instructions

AI Gateway and Agent Orchestration: LangGraph agents, LLM provider routing, Graph Compiler, RAG pipeline, tool dispatch, and protocol adapters.

## Entry & Execution
- **Workspace**: `services/router/`
- **Run**: `uv run python -m contextunity.router` (gRPC) or `contextunity.router serve` (API)
- **Tests**: `uv run --package contextunity-router pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/router/
├── modules/
│   ├── models/                    # LLM registry + providers
│   │   ├── base.py                # BaseModel → BaseLLM hierarchy + retry loop
│   │   ├── types.py               # ModelRequest, ModelType, error types
│   │   ├── registry/              # ModelRegistry, FallbackModel (budget_usd)
│   │   └── llm/                   # 12 providers: openai, anthropic, vertex, groq, perplexity, rlm, ...
│   ├── retrieval/rag/             # RAG pipeline (3 modules)
│   ├── providers/storage/         # BrainProvider
│   ├── tools/                     # LLM tool registry
│   │   ├── security_tools.py      # Shield tools (auto-discovered)
│   │   ├── privacy_tools.py       # Zero tools (auto-discovered)
│   │   └── brain_memory_tools.py  # Memory tools
│   ├── connectors/                # Data source connectors
│   └── protocols/                 # A2A, AG-UI adapters
│
├── cortex/                        # AI orchestration core
│   ├── graphs/                    # LangGraph agents
│   │   ├── dispatcher.py          # Central graph router (builtin_graphs dict)
│   │   ├── dispatcher_agent/      # Dispatcher agent
│   │   ├── compiler/              # ⭐ Graph Compiler Engine
│   │   │   ├── builder.py         # build_from_template(), build_local_graph()
│   │   │   ├── template_loader.py # YAML → Pydantic validation (TemplateDefinition)
│   │   │   ├── platform_registry.py  # PlatformToolRegistry singleton
│   │   │   ├── validation.py      # DAG validation, cycle detection
│   │   │   ├── topology.py        # Edge auto-completion, tool ref parsing
│   │   │   ├── node_factory.py    # Node compilation dispatch (type → executor)
│   │   │   ├── state.py           # Condition routing, create_condition()
│   │   │   ├── node_executors/    # Per-type node execution (llm, agent, platform, federated)
│   │   │   └── platform_tools/    # 22 platform tool modules (one per capability)
│   │   │       ├── __init__.py    # Registry init: register_all_platform_tools()
│   │   │       ├── extract.py, intent.py, retrieve.py, ground.py  # RAG pipeline
│   │   │       ├── generate.py, reflect.py, suggest.py, no_results.py  # RAG output
│   │   │       ├── synthesizer.py, visualize.py, formatter.py, memory.py  # SQL + utility
│   │   │       ├── content.py     # 7 universal content tools (router_classify, etc.)
│   │   │       ├── rlm.py         # RLM processing (router_rlm_process)
│   │   │       ├── language.py    # Grammar/spelling (language_tool_check)
│   │   │       ├── brain.py       # Brain search + memory tools
│   │   │       ├── shield.py      # Shield scanning tools
│   │   │       ├── worker.py      # Worker workflow tools
│   │   │       ├── zero.py        # Zero privacy tools
│   │   │       └── web_search.py  # Web search grounding
│   │   ├── dispatcher_agent/      # Multi-agent dispatcher graph
│   │   └── states/                # Shared graph state schemas
│   ├── templates/                 # ⭐ YAML graph templates (5 built-in)
│   │   ├── retrieval_augmented.yaml  # Unified RAG + SQL analytics
│   │   ├── gardener.yaml             # Product normalisation pipeline
│   │   ├── enricher.yaml             # Product enrichment pipeline
│   │   ├── rlm_bulk_matcher.yaml     # RLM-based bulk matching
│   │   └── news_pipeline.yaml        # News processing pipeline
│   ├── utils/                     # Shared utilities
│   │   └── messages.py            # format_conversation_history() — centralised message formatting
│   ├── services/graph/            # GraphService (modular)
│   ├── runners/                   # Graph entry points
│   └── prompting/                 # Prompt management
│
├── service/                       # gRPC service (mixin-based)
│   ├── dispatcher_service.py      # DispatcherService (composes mixins)
│   ├── server.py                  # gRPC server setup
│   ├── payloads.py                # Request/response payloads
│   ├── helpers.py                 # Error response factory (type-aware sanitization)
│   ├── security.py                # validate_dispatcher_access
│   ├── graph_registration.py      # Graph compilation and registry management
│   ├── registration_auth.py       # Three-layer tenant auth for registration
│   ├── stream_executors.py        # StreamExecutorManager (bidi routing)
│   ├── tool_factory.py            # Tool instantiation for compiled graphs
│   └── mixins/                    # execution, registration, stream, persistence
│
├── core/                          # Configuration and infrastructure
│   ├── config/                    # RouterConfig (Pydantic sections)
│   ├── plugins.py                 # Plugin manifest + PluginContext (capability-gated registration)
│   ├── registry.py                # Graph + tool registry + scan()
│   └── ...                        # flow_manager, memory, brain_token, state, types, interfaces
│
├── api/                           # REST/HTTP API (FastAPI)
└── cli/                           # CLI commands
```

## Strict Boundaries
- **Model Registry ONLY**: All LLM calls go through `model_registry`. FORBIDDEN: direct provider imports in `cortex/graphs/`.
- **ContextUnit Protocol**: All data crossing module boundaries uses `ContextUnit` from `contextunity.core`.
- **Project Isolation**: No hardcoded project-specific logic. Use plugin framework (`PluginContext`) or manifest-driven tool registrations.
- **Config-First**: Use `RouterConfig` classes. No direct `os.environ`.
- **No RAG Logic**: Router handles routing and orchestration; Brain handles retrieval storage.
- **Factory + Strict Config**: All graphs MUST use Pydantic config injection, never hardcoded models in nodes.
- **Zero Domain Imports in Platform Tools**: `content.py` tools MUST NOT import from `commerce/`, `news_engine/`, or any domain package. They are pure LLM capabilities.

## Graph Compiler (MANDATORY KNOWLEDGE)

The Graph Compiler is the core engine for graph construction. All new graphs MUST use templates.

### How it works
1. `load_template("name")` — loads YAML from `cortex/templates/`, validates via `TemplateDefinition` Pydantic model
2. `build_from_template("name", overrides={}, config={})` — merges consumer overrides + template defaults, compiles to `StateGraph`
3. Each node is dispatched via `PlatformToolRegistry` based on `tool_binding`
4. Every node wrapped by `make_secure_node()` — token scope check + attenuation

### Node types
```
type: llm          # One direct model call, no tool loop
type: agent        # Model call + tool-calling loop
type: tool         # Deterministic tool execution
type: embeddings   # Embeddings model call
```

Node types are validated at compile time via `Literal["llm", "embeddings", "agent", "tool"]`.

### Template structure (v1alpha6)
```yaml
name: template_name
version: "1.0"
defaults:
  model: openai/gpt-4o
nodes:
  - name: my_node
    type: tool               # llm | agent | tool (platform via tool_binding)
    tool_binding: router_*   # registered in PlatformToolRegistry
    config:
      output_mode: direct    # executor-agnostic (NodeConfig)
      tool_config:            # tool-specific (ToolBindingConfig)
        top_k: 10
        rerank: true
edges:
  - from_node: __start__
    to_node: my_node
  - from_node: my_node
    to_node: __end__
config:
  max_retries: 2
  timeout: 120
```

### Node config architecture
- **`NodeConfig`** — executor-agnostic keys (`output_mode`, `state_output_key`, `tool_choice`, `max_tool_calls`, `retry`)
- **`ToolBindingConfig`** — tool-specific keys nested under `tool_config` (82 fields: `top_k`, `collection`, `search_depth`, etc.)
- **`config_resolver.py`** — 3-level merge (node → graph → router defaults) with **deep merge for `tool_config`** — graph-wide tool defaults survive per-node overrides
- **`platform.py`** — reads strictly from `node_config.get("tool_config", {})`. No flat fallback.
- **`retry`** — per-node retry policy override (3rd tier: node_config → per-type → global)

### Platform Tool categories (29 registered bindings)
| Category | Source | Bindings |
|----------|--------|----------|
| RAG pipeline | `extract.py`, `intent.py`, `retrieve.py`, `ground.py`, `generate.py`, `reflect.py`, `suggest.py`, `no_results.py` | 8 |
| SQL analytics | `synthesizer.py`, `visualize.py`, `formatter.py` + builder inline | 4 |
| Universal content | `content.py` | 7 (`router_classify`, `router_generate_content`, `router_review_content`, `router_filter_content`, `router_plan_content`, `router_match_semantic`, `router_rlm_process`) |
| RLM | `rlm.py` | 1 (`router_rlm_process`) |
| Language | `language.py` | 1 (`language_tool_check`) |
| Brain | `brain.py` | 3 (`brain_search`, `brain_memory_read`, `brain_memory_write`) |
| Shield | `shield.py` | 1 (`shield_scan`) |
| Worker | `worker.py` | 2 (`worker_start_workflow`, `worker_execute_code`) |
| Zero | `zero.py` | 1 (`zero_scan_pii`) |
| Web | `web_search.py` | 1 (`router_web_search`) |

### Key files
- **`compiler/types.py`** — `ToolBindingConfig`, `NodeConfig`, `NodeMeta`, `CompilerNodeSpec` (single source of truth for types)
- **`compiler/config_resolver.py`** — `resolve_node_config()` with `_merge_layer()` for deep `tool_config` merge
- **`compiler/builder.py`** — `build_from_template()`, `build_local_graph()`, override merging
- **`compiler/template_loader.py`** — `TemplateDefinition`, `TemplateConfig` (frozen, extra=forbid), edge normalisation
- **`compiler/platform_registry.py`** — `PlatformToolRegistry` singleton, `ToolRegistration` dataclass
- **`compiler/validation.py`** — `_SELF_HOSTED_PREFIXES` for router_/language_ tools
- **`compiler/platform_tools/__init__.py`** — `register_all_platform_tools()` wires all 29 bindings

### Dispatcher (graph routing)
`dispatcher.py` → `builtin_graphs` dict maps names to template builders:
```python
builtin_graphs = {
    "rag_retrieval": lambda: build_from_template("retrieval_augmented"),
    "sql_analytics": lambda: build_from_template("retrieval_augmented"),
    "gardener": lambda: build_from_template("gardener"),
    "enricher": lambda: build_from_template("enricher"),
    "news_pipeline": lambda: build_from_template("news_pipeline"),
    "rlm_bulk_matcher": lambda: build_from_template("rlm_bulk_matcher"),
    "dispatcher": build_dispatcher_graph,
}
```

## Plugin System (IMPORTANT)

Plugins extend Router capabilities (tools, providers, connectors, transformers) **without modifying core code**. They are complementary to manifest-driven graphs — manifests define *what graphs to run*, plugins define *what the Router can do*.

### How it works
1. Router scans `[plugins].paths` directories from `settings.toml` at startup
2. Each plugin subdirectory must contain `plugin.yaml` (Pydantic-validated `PluginManifest`)
3. Router creates a `PluginContext` scoped to the plugin's declared `capabilities`
4. Router imports `entry_point` and calls `on_load(ctx: PluginContext)`
5. Plugin registers via `ctx.register_tool()`, `ctx.register_provider()`, etc.

### Capability enforcement
`PluginContext` gates every registration call against declared capabilities:
```python
# If plugin declares capabilities: [tools] but tries to register a graph:
ctx.register_graph("my-graph", builder)  # → PermissionError: lacks 'graphs' capability
```

### Available capabilities
| Capability | Method | What it registers |
|:-----------|:-------|:------------------|
| `tools` | `ctx.register_tool(instance)` | LLM function-calling tools |
| `providers` | `ctx.register_provider(name, cls)` | LLM provider backends |
| `connectors` | `ctx.register_connector(name, cls)` | Data source adapters |
| `transformers` | `ctx.register_transformer(name, cls)` | Processing stages |
| `graphs` | `ctx.register_graph(name, builder)` | Graph state machines |

### Key files
- **`core/plugins.py`** — `PluginManifest`, `PluginContext`, `load_plugin()`, `load_manifest()`, `get_loaded_plugins()`, `reset_plugins()`
- **`core/registry.py`** — `scan()` function that discovers plugins in configured paths
- **`tests/unit/test_plugins.py`** — Full test coverage for manifest validation, capability enforcement, loading lifecycle

## Model Registry (MANDATORY)

```python
from contextunity.router.modules.models import model_registry
from contextunity.router.core import get_core_config

config = get_core_config()
model = model_registry.get_llm_with_fallback(
    key=config.models.default_llm,
    fallback_keys=config.models.fallback_llms,
    strategy="fallback",
    config=config,
)
```

### Error Handling for Fallback
Providers MUST convert SDK errors to typed exceptions:
```python
from ..types import ModelQuotaExhaustedError, ModelRateLimitError
# QuotaExhausted → immediate fallback, RateLimited → fallback with delay
```

### Reasoning Models (gpt-5, o1, o3)
```python
if is_reasoning_model:
    bind_kwargs = {"max_completion_tokens": 8000}  # Temperature must be 1
else:
    bind_kwargs = {"max_tokens": 2000, "temperature": 0.7}
```

### Model Resolution (3-level hierarchy)
Models resolve: `per-node model` → `graph defaults.model` → `CU_ROUTER_DEFAULT_LLM`.

```yaml
# In template YAML:
defaults:
  model: openai/gpt-4o              # Level 2: graph default
nodes:
  - name: classify
    model: vertex/gemini-2.5-flash   # Level 1: per-node override
  - name: generate
    # no model → uses graph default (openai/gpt-4o)
    # if graph default also empty → CU_ROUTER_DEFAULT_LLM (Level 3)
```

Secret refs follow the same chain: `node.model_secret_ref` → `config.default_model_secret_ref` → `RouterConfig`.

## Model Type Hierarchy

```
BaseModel (Identity: provider, model_name, model_key, _provider_info)
├── BaseLLM (Text generation: generate(), stream(), retry loop)
│   ├── OpenAILLM, AnthropicLLM, VertexLLM, GroqLLM, ...
│   └── FallbackModel (orchestrator: budget_usd, candidate sequencing)
└── BaseEmbeddings (Vector: embed_text(), embed_batch())
```

## Retry & Cost Governance

### Three-tier retry hierarchy
```yaml
# In contextunity.project.yaml:
policy:
  models:
    retry:                    # Tier 1: Global defaults
      max_attempts: 2
      backoff: exponential
    llm:
      retry:                  # Tier 2: Per-type override
        retry_on: [rate_limit, timeout, network, response_format]
        max_attempts: 3

# Per-node (in graph nodes):
nodes:
  - name: planner
    config:
      retry:                  # Tier 3: Per-node override (highest priority)
        max_attempts: 3
        retry_on: [rate_limit, timeout, network, response_format]
```

### Error taxonomy
| Error | Retryable | Fallbackable | Trigger |
|-------|-----------|--------------|------|
| `ConnectionError` / 5xx | ✅ | ✅ | `network` |
| `ModelTimeoutError` | ✅ | ✅ | `timeout` |
| `ModelRateLimitError` | ✅ | ✅ | `rate_limit` |
| `ModelResponseFormatError` | ✅ (opt-in) | ✅ | `response_format` |
| `ModelQuotaExhaustedError` | ❌ | ✅ | — |
| `ModelBudgetExceededError` | ❌ | ❌ (hard stop) | — |

### Per-node cost budget (`budget_usd`)
Set `budget_usd` in `models` policy to cap total cost across all model candidates (primary + fallbacks + retries). When exceeded → `ModelBudgetExceededError` (hard stop, no fallback).

```yaml
policy:
  models:
    budget_usd: 0.50       # Hard cap per-node
    llm:
      default: openai/gpt-5-mini
      fallback: [vertex/gemini-2.5-flash]
```

### RLM (Recursive Language Models)
RLM wraps any base LLM with a REPL environment for massive context (50k+ items). The `rlm/` prefix triggers the wrapper:
- `rlm/gpt-5-mini` — GPT-5-mini with REPL recursion
- `rlm/claude-sonnet` — Claude with REPL recursion
- `rlm/gemini-2.5-flash` — Gemini with REPL recursion

**RLM is task-agnostic** — not just product matching. Use for bulk dedup, taxonomy classification, large-scale analysis.

**Direct Python API** (inside a graph node):
```python
model = model_registry.create_llm(
    "rlm/gpt-5-mini",
    config=config,
    environment="docker",         # local | docker | modal | prime
    verbose=True,
)

# Pass data as REPL variables — NOT in prompt context
result = await model.generate(
    ModelRequest(
        system="You are a product matching expert...",
        parts=[TextPart(text=matching_prompt)],
        temperature=0.3,
        max_output_tokens=50000,
    ),
    custom_tools={
        "supplier_products": supplier_list,  # 50k items as Python variable
        "site_products": site_list,          # 10k items as Python variable
    },
)
```

**Via YAML template** (platform tool binding):
```yaml
nodes:
  - name: rlm_process
    type: tool
    tool_binding: router_rlm_process
    model: rlm/gpt-5-mini
    config:
      output_mode: direct
      tool_config:
        rlm_environment: docker
        max_iterations: 15
        max_timeout: 300
```

**In multi-graph manifest** (consumer project), attach toolkit classes and optional per-graph overrides — federated handlers come from templates + toolkits, not a graph-level map:
```yaml
router:
  graph:
    rlm_bulk_matcher:
      template: "yaml:rlm_bulk_matcher"
      toolkits:
        - MatcherTools
      overrides:
        defaults:
          model: rlm/gpt-5-mini
```

## Security Architecture

### Token as Single Point of Truth (SPOT)
Identity fields (`user_id`, `tenant_id`) are **never** in request payloads. `ContextToken` is the exclusive source.

### SecureNode Wrapping (Graph Compiler)
Every compiled node is wrapped via `make_secure_node()`:
1. Token extraction from state
2. Scope verification against tool's `required_scopes`
3. Token attenuation — scoped-down permissions per-node
4. Execution with attenuated token
5. Error boundary — typed `PlatformServiceError`

### Worker Callbacks and ExecuteNode (Isolated Execution)
Worker processes (like Temporal workflows) running remote jobs can offload single node execution back to Router over gRPC using `ExecuteNode`.
To prevent executing arbitrary nodes randomly:
1. Manifests MUST explicitly expose individual safe nodes in the graph's `router_callbacks: ["my_node_name"]` array.
2. The caller token MUST have `router:execute_node` scope and valid `project_id` bindings.
3. Node configuration is verified against exact snapshot parameters bound at graph compilation.

### Config Immutability (Security by Construction)
All platform tool configs enforce:
- `frozen=True` — prevents runtime mutation
- `extra="forbid"` — rejects unknown fields (blocks injection)
- Bounded fields (`ge`, `le`) — prevents resource exhaustion

### Three-Layer Registration Security
| Layer | Check | Implementation |
|-------|-------|---------------|
| **A** | `project_id ∈ token.allowed_tenants` | Token tenant binding |
| **B** | `tools:register:{project_id}` permission | `has_registration_access()` |
| **C** | Redis project ownership record | `verify_project_owner()` |

### SecureTool
Every registered tool is wrapped in `SecureTool` with `bound_tenant` enforcement. Tools require `tool:{name}` permission.

### Shield Pre-LLM Guard
Dispatcher calls `self._guard.check_input()` before every LLM call (Enterprise). Uses SPOT pattern — end-user token propagated to Shield.

## Configuration

| Variable | Description |
|----------|-------------|
| `ROUTER_PORT` | gRPC server port (default 50050) |
| `REDIS_URL` | Service discovery and persistence |
| `CU_ROUTER_DEFAULT_LLM` | Baseline LLM (e.g. `openai/gpt-5-mini`) |
| `CU_ROUTER_FALLBACK_LLMS` | Comma-separated global fallback chain |
| `CU_BRAIN_GRPC_URL` | Override for Brain host |
| `CU_SHIELD_GRPC_URL` | Override for Shield host |

## Golden Paths

### Adding a New LLM Provider
1. Create `modules/models/llm/newprovider.py` — subclass `BaseLLM`, implement `_generate()` and `_stream()`
2. Call `super().__init__(provider="newprovider", model_name=name)` — auto-wires identity, cost estimation, ProviderInfo
3. **CRITICAL**: Add to `BUILTIN_LLMS` in `modules/models/registry.py`
4. Add config section in `core/config/sections/`
5. Set `max_retries=0` in SDK — `BaseLLM.generate()` handles retries natively
6. Convert SDK errors to typed exceptions (`ModelRateLimitError`, `ModelQuotaExhaustedError`)
7. Add tests: `tests/unit/test_newprovider_llm.py`

### Adding a Graph Template
1. Create YAML in `cortex/templates/my_template.yaml`
2. Define nodes with `type: tool` + `tool_binding: router_*`, `type: tool` + `tool_binding: federated:*`, `type: agent`, or `type: llm`
3. Define edges with `from_node`/`to_node` (v1alpha6 format)
4. Place tool-specific config under `tool_config:` in each node's `config:` block
5. Add template name to `builtin_graphs` in `dispatcher.py`
6. Tests: template loads via `load_template()`, graph compiles via `build_from_template()`

### Adding a Platform Tool
1. Create executor: `async def _my_executor(state: dict[str, Any], config: MyConfig) -> dict[str, Any]`
2. Create Pydantic config: `class MyConfig(BaseModel, frozen=True)` with `extra="forbid"`
3. Register in `register_router_*_tools(registry)` with `required_scopes=["router:execute"]`
4. Wrap exceptions in `PlatformServiceError` — no bare `except Exception`
5. Tests: config validation (frozen, forbid, bounds), registration, scope enforcement

### Adding a Cortex Graph (legacy imperative — deprecated for new graphs)
1. Create `cortex/graphs/mygraph/` with `graph.py`, `state.py`, `steps.py`
2. Define `GraphConfig(BaseModel)` with Pydantic validation
3. Create node factories: `make_*(model_key, ...)` closures
4. Register via `@register_graph("mygraph")` or dispatcher config
5. Add tests using mock gRPC streams

### Adding a Config Section
1. Create Pydantic `BaseSettings` in `core/config/sections/`
2. Wire into `RouterConfig` composition
3. Add env var aliases

### Writing a Plugin
1. Create a directory: `my-plugin/`
2. Write `plugin.yaml` with `name`, `version`, and `capabilities` list
3. Write `plugin.py` with `def on_load(ctx: PluginContext) -> None:`
4. Register via `ctx.register_tool()` / `ctx.register_provider()` / etc.
5. Add the parent directory to `[plugins].paths` in `settings.toml`
6. Tests: use `reset_plugins()` to clean registry between tests

### Adding a Core Router Tool
1. Create tool function in `modules/tools/`
2. Register via `@tool_registry.register`
3. Ensure `SecureTool` wrapping with proper permissions

### Adding a Federated Toolkit (External Projects)
1. Subclass `FederatedToolkit` (`from contextunity.core.sdk.toolkit import FederatedToolkit`)
2. Decorate async methods with `@tool(timeout=x, retries=y)`
3. For singleton DB connections, use `class MyToolkit(FederatedToolkit, stateful=True):`
4. Access BiDi runtime context inside methods via `self.ctx`
5. Attach to `contextunity.project.yaml` via `router.toolkits` or `router.graph.<name>.toolkits`

## Agent Wrapper Contract
- Node functions MUST return `dict` (partial state update)
- Async steps MUST be `await`ed — returning coroutine crashes LangGraph
- Platform tool executors follow `(state: dict[str, Any], config: ConfigModel) -> dict[str, Any]`

## Further Reading
- [Astro Docs: ContextRouter](../../docs/website/src/content/docs/router/)
- [Graph Compiler & Templates](../../docs/website/src/content/docs/router/graph-compiler.md)
- [Plugin System & PluginContext API](../../docs/website/src/content/docs/router/yaml-plugins.md)
- [Router Operations Skill](../../.agents/skills/contextunity-router-internals/SKILL.md)
