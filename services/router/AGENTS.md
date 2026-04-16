# ContextRouter — Agent Instructions

AI Gateway and Agent Orchestration: LangGraph agents, LLM provider routing, Graph Compiler, RAG pipeline, tool dispatch, and protocol adapters.

## Entry & Execution
- **Workspace**: `services/router/`
- **Run**: `uv run python -m contextunity.router` (gRPC) or `contextunity.router serve` (API)
- **Tests**: `uv run --package contextunity-router pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agent/skills/code_standards/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/router/
├── modules/
│   ├── models/                    # LLM registry + providers
│   │   ├── registry.py            # BUILTIN_LLMS (CRITICAL!)
│   │   ├── types.py               # ModelRequest, error types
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
│   │   │   ├── builder.py         # build_from_template(), build_custom_graph()
│   │   │   ├── template_loader.py # YAML → Pydantic validation (TemplateDefinition)
│   │   │   ├── platform_registry.py  # PlatformToolRegistry singleton
│   │   │   ├── validation.py      # DAG validation, cycle detection
│   │   │   └── platform_tools/    # Platform tool adapters
│   │   │       ├── router.py      # 8 RAG pipeline tools (router_extract_query, router_detect_intent, etc.)
│   │   │       ├── router_sql.py  # 4 SQL analytics tools (router_sql_plan, etc.)
│   │   │       ├── router_content.py  # 6 universal content tools (router_classify, etc.)
│   │   │       ├── brain.py       # Brain integration tools
│   │   │       └── services.py    # Shield, Zero, Worker tools
│   │   ├── rag_retrieval/         # RAG node business logic (preserved as router_* tool implementations)
│   │   ├── commerce/              # Commerce subgraphs (gardener, enricher, matcher, writer, lexicon, chat)
│   │   └── news_engine/           # News pipeline subgraphs (harvest, archivist, showrunner, agents)
│   ├── templates/                 # ⭐ YAML graph templates
│   │   ├── retrieval_augmented.yaml  # Unified RAG + SQL analytics
│   │   ├── gardener.yaml             # Product normalisation pipeline
│   │   ├── enricher.yaml             # Product enrichment pipeline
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
│   ├── security.py                # validate_dispatcher_access
│   ├── stream_executors.py        # StreamExecutorManager (bidi routing)
│   └── mixins/                    # execution, registration, stream, persistence
│
├── core/                          # Configuration and infrastructure
│   ├── config/                    # RouterConfig (Pydantic sections)
│   ├── plugins.py                 # Plugin manifest, loading
│   ├── registry.py                # Graph + tool registry
│   └── ...                        # flow_manager, memory, brain_token, state, types, interfaces
│
├── api/                           # REST/HTTP API (FastAPI)
└── cli/                           # CLI commands
```

## Strict Boundaries
- **Model Registry ONLY**: All LLM calls go through `model_registry`. FORBIDDEN: direct provider imports in `cortex/graphs/`.
- **ContextUnit Protocol**: All data crossing module boundaries uses `ContextUnit` from `contextunity.core`.
- **Project Isolation**: No hardcoded project-specific logic. Use plugin framework or tool registrations.
- **Config-First**: Use `RouterConfig` classes. No direct `os.environ`.
- **No RAG Logic**: Router handles routing and orchestration; Brain handles retrieval storage.
- **Factory + Strict Config**: All graphs MUST use Pydantic config injection, never hardcoded models in nodes.
- **Zero Domain Imports in Platform Tools**: `router_content.py` tools MUST NOT import from `commerce/`, `news_engine/`, or any domain package. They are pure LLM capabilities.

## Graph Compiler (MANDATORY KNOWLEDGE)

The Graph Compiler is the core engine for graph construction. All new graphs MUST use templates.

### How it works
1. `load_template("name")` — loads YAML from `cortex/templates/`, validates via `TemplateDefinition` Pydantic model
2. `build_from_template("name", overrides={}, config={})` — merges consumer overrides + template defaults, compiles to `StateGraph`
3. Each node is dispatched via `PlatformToolRegistry` based on `tool_binding`
4. Every node wrapped by `make_secure_node()` — token scope check + attenuation

### Template structure
```yaml
name: template_name
version: "1.0"
defaults:
  model: openai/gpt-4o
nodes:
  - name: my_node
    type: platform           # platform | federated | llm
    tool_binding: router_*   # registered in PlatformToolRegistry
    config:
      output_mode: direct    # direct = state passthrough
edges:
  - from: __start__
    to: my_node
  - from: my_node
    to: __end__
config:
  max_retries: 2
  timeout: 120
```

### Platform Tool categories
| Prefix | Source | Count |
|--------|--------|-------|
| `router_` (RAG) | `platform_tools/router.py` | 8 tools |
| `router_sql_` | `platform_tools/router_sql.py` | 4 tools |
| `router_` (content) | `platform_tools/router_content.py` | 7 tools (incl. `router_rlm_process`) |
| `brain_` | `platform_tools/brain.py` | varies |
| `shield_`, `zero_`, `worker_`, `language_` | `platform_tools/services.py` | varies |

### Key files
- **`compiler/builder.py`** — `build_from_template()`, `build_custom_graph()`, override merging
- **`compiler/template_loader.py`** — `TemplateDefinition`, `TemplateConfig` (frozen, extra=forbid), edge normalisation
- **`compiler/platform_registry.py`** — `PlatformToolRegistry` singleton, `ToolRegistration` dataclass
- **`compiler/validation.py`** — `_SELF_HOSTED_PREFIXES` for router_/language_ tools

### Dispatcher (graph routing)
`dispatcher.py` → `builtin_graphs` dict maps names to builders:
```python
builtin_graphs = {
    "rag_retrieval": lambda: build_from_template("retrieval_augmented"),
    "sql_analytics": lambda: build_from_template("retrieval_augmented"),
    "gardener": lambda: build_from_template("gardener"),
    "enricher": lambda: build_from_template("enricher"),
    "news_pipeline": lambda: build_from_template("news_pipeline"),
    "commerce": build_commerce_graph,       # stays until domain migration
    "news_engine": build_news_engine_graph, # stays until domain migration
    "dispatcher": build_dispatcher_graph,
    ...
}
```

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
    type: platform
    tool_binding: router_rlm_process
    model: rlm/gpt-5-mini
    config:
      rlm_environment: docker
      max_iterations: 15
      max_timeout: 300
```

**In multi-graph manifest** (consumer project):
```yaml
graphs:
  rlm_bulk_matcher:
    template: "yaml:rlm_bulk_matcher"
    overrides:
      defaults:
        model: rlm/gpt-5-mini
    federated_tools:
      export_unmatched_products:
        handler: "commerce.matcher.export_unmatched"
      export_site_products:
        handler: "commerce.matcher.export_site"
      bulk_link_products:
        handler: "commerce.matcher.bulk_link"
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
| `ROUTER_PORT` | gRPC server port (default 50052) |
| `REDIS_URL` | Service discovery and persistence |
| `CU_ROUTER_DEFAULT_LLM` | Baseline LLM (e.g. `openai/gpt-5-mini`) |
| `CU_ROUTER_FALLBACK_LLMS` | Comma-separated global fallback chain |
| `CU_BRAIN_GRPC_URL` | Override for Brain host |
| `CU_SHIELD_GRPC_URL` | Override for Shield host |

## Golden Paths

### Adding a New LLM Provider
1. Create `modules/models/llm/newprovider.py` — implement `generate()` and `stream()`
2. **CRITICAL**: Add to `BUILTIN_LLMS` in `modules/models/registry.py`
3. Add config section in `core/config/sections/`
4. Set `max_retries=0` in SDK — FallbackModel handles retries
5. Add tests: `tests/unit/test_newprovider_llm.py`

### Adding a Graph Template
1. Create YAML in `cortex/templates/my_template.yaml`
2. Define nodes with `type: platform` + `tool_binding: router_*` (or federated/llm)
3. Define edges with `from`/`to` (compiler normalises to `from_node`/`to_node`)
4. Add template name to `builtin_graphs` in `dispatcher.py`
5. Tests: template loads via `load_template()`, graph compiles via `build_from_template()`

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

### Adding a Tool
1. Create tool function in `modules/tools/`
2. Register via `@tool_registry.register`
3. Ensure `SecureTool` wrapping with proper permissions

## Agent Wrapper Contract
- Node functions MUST return `dict` (partial state update)
- Async steps MUST be `await`ed — returning coroutine crashes LangGraph
- Platform tool executors follow `(state: dict[str, Any], config: ConfigModel) -> dict[str, Any]`

## Further Reading
- [Astro Docs: ContextRouter](../../docs/website/src/content/docs/router/)
- [Graph Compiler & Templates](../../docs/website/src/content/docs/router/graph-compiler.md)
- [Router Operations Skill](../../.agent/skills/router_ops/SKILL.md)
