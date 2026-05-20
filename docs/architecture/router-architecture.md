# Router Service Architecture

ContextRouter is the reasoning, routing, and tool coordination gateway of the ContextUnity ecosystem. It exposes gRPC and HTTP/REST endpoints to execute LangGraph agents, enforce compliance, and dispatch tools.

## Directory Layout

```
services/router/src/contextunity/router/
├── cortex/
│   ├── compiler/                  # ⭐ Graph Compiler Engine
│   │   ├── builder.py             # build_from_template(), build_local_graph()
│   │   ├── template_loader.py     # YAML -> TemplateDefinition Pydantic models
│   │   ├── platform_registry.py   # PlatformToolRegistry singleton
│   │   ├── node_factory.py        # Node compilation dispatch
│   │   ├── state.py               # State management
│   │   ├── validation.py          # DAG validation & cycle detection
│   │   ├── topology.py            # Edge auto-completion
│   │   ├── node_executors/        # Executors: agent, federated, llm, platform
│   │   ├── platform_tools/        # 29 platform tool bindings
│   │   └── templates/             # YAML templates (gardener, enricher, RAG, etc.)
│   ├── dispatcher_agent/          # Dispatcher agent graph
│   ├── privacy/                   # PII masking (anonymizer, masker, rules)
│   ├── subagents/                 # Sub-agent execution (orchestrator, spawner)
│   ├── services/                  # Graph execution services (local, postgres)
│   ├── dispatcher.py              # Central built-in graph mapping
│   ├── secure_node.py             # make_secure_node() wrapper
│   └── builder.py                 # Imperative/legacy graph builder
│
├── modules/
│   ├── models/                    # Model registry & LLM providers
│   │   ├── base.py                # BaseLLM & BaseModel classes
│   │   ├── types.py               # ModelRequest, ModelType, ModelResponse
│   │   ├── registry/              # ModelRegistry, FallbackModel (budget_usd)
│   │   └── llm/                   # 12 providers (openai, vertex, anthropic, etc.)
│   ├── retrieval/rag/             # RAG pipeline implementation
│   ├── providers/storage/         # Storage providers (postgres, brain, gcs)
│   └── tools/                     # Core tool registry (brain memory, security, privacy)
│
├── service/                       # gRPC service layer
│   ├── dispatcher_service.py      # DispatcherService class
│   ├── server.py                  # gRPC server entry point
│   ├── payloads.py                # gRPC request/response mappings
│   ├── registration_auth.py       # Three-layer authentication logic
│   └── mixins/                    # execution, registration, persistence mixins
│
├── api/                           # REST API layer (FastAPI)
├── core/                          # Configuration and plugin systems
└── cli/                           # Command-line interface
```

---

## Graph Compiler (MANDATORY KNOWLEDGE)

The Graph Compiler is the core engine for graph construction. All new graphs MUST use templates.

### How it works
1. **Load Template**: `load_template("name")` loads YAML from `cortex/templates/` and validates it via the `TemplateDefinition` Pydantic model.
2. **Build from Template**: `build_from_template("name", overrides={}, config={})` merges consumer overrides with template defaults, and compiles the result into a LangGraph `StateGraph`.
3. **Platform Tool Dispatch**: Each node is dispatched via `PlatformToolRegistry` based on the specified `tool_binding`.
4. **Secure Node Wrapping**: Every node function is wrapped by `make_secure_node()`, which performs token scope checking and attenuation.

### Node types
The compiler supports four distinct node types, validated at compile time:
* `llm`: One direct model call, no tool-calling loop.
* `agent`: Model call coupled with a loop for function-calling.
* `tool`: Deterministic tool execution.
* `embeddings`: Embeddings model invocation.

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
      tool_config:           # tool-specific (ToolBindingConfig)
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

### Platform Tool Categories (registered bindings)
| Category | Source Modules | Description / Bindings |
|----------|----------------|------------------------|
| **RAG pipeline** | `extract.py`, `intent.py`, `retrieve.py`, `ground.py`, `generate.py`, `reflect.py`, `suggest.py`, `formatter.py`, `synthesizer.py`, `web_search.py`, `no_results.py` | 11 bindings covering query extraction, retrieval, web search, formatting, and grounding. |
| **SQL analytics** | `sql_planner.py`, `sql_executor.py`, `sql_verifier.py`, `sql_visualizer.py` | 4 bindings for planning, executing, verifying, and visualizing analytical SQL queries. |
| **Universal content** | `content.py` | 6 bindings: `router_classify`, `router_generate_content`, `router_review_content`, `router_filter_content`, `router_plan_content`, `router_match_semantic`. |
| **RLM** | `rlm.py` | 1 binding: `router_rlm_process` for massive context processing. |
| **Language** | `language.py` | 1 binding: `language_tool_check` for grammar and spelling verification. |
| **Brain** | `brain/` | 3 bindings: `brain_search`, `brain_memory_read`, `brain_memory_write`. |
| **Shield** | `shield.py` | 1 binding: `shield_scan` for real-time safety/compliance checks. |
| **Worker** | `worker.py` | 2 bindings: `worker_start_workflow`, `worker_execute_code`. |
| **Ingest** | `ingest.py` | 1 binding: `router_file_download` for retrieving external files. |

### Dispatcher Graph Routing
The `dispatcher.py` module defines the central router, mapping names to template builders via the `builtin_graphs` dictionary:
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

---

## Federated Toolkits

Federated Toolkits (defined in `contextunity.core.sdk.toolkit`) enable client-side projects to expose local functions to remote LLMs.

### Lifecycle & Mechanics
1. **Toolkit Creation**: Subclass `FederatedToolkit` and decorate target methods with `@tool`.
2. **State Management**: If `stateful=True`, a singleton toolkit instance is cached for the duration of the gRPC session (e.g. to share database clients).
3. **Execution Context**: The current request metadata is dynamically bound to `self.ctx` (`FederatedToolCallContext`) before calling any decorated method.
4. **BiDi Resolution**: Tool invocations triggered by the Router are routed back down the bi-directional gRPC stream to be executed on the client machine.
```
Router (LLM node) → BiDi stream → Client Federated Tool → execution → returns output → Router continues
```

---

## Model Registry & Invariants

All LLM calls inside graph nodes must utilize the global `model_registry`.

### Invariants & Rules
* **No Direct Imports**: Never import concrete providers directly (e.g. `from contextunity.router.modules.models.llm.openai import OpenAILLM`).
* **No Direct Instantiations**: Do not instantiate providers manually (`OpenAILLM(...)`).
* **Always Query Registry**: Obtain model instances via the registry wrapper:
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

### Fallback Model & Error Handling
Providers MUST convert SDK-specific errors into typed exceptions.
* `ModelQuotaExhaustedError` -> triggers immediate fallback to the next model in the fallback chain.
* `ModelRateLimitError` -> triggers fallback execution after a configured delay.

### Reasoning Models Constraints (GPT-5, O1, O3)
Reasoning models require modified parameter signatures:
* **Max Tokens**: Use `max_completion_tokens` instead of `max_tokens` (since reasoning tokens count towards completion).
* **Temperature**: Must be exactly `1.0` (reasoning models do not support arbitrary temperature overrides).

### Model Resolution (3-Level Hierarchy)
Models resolve dynamically according to the following precedence:
`per-node model override` → `graph defaults.model` → `CU_ROUTER_DEFAULT_LLM`.

```yaml
# In template YAML:
defaults:
  model: openai/gpt-4o              # Level 2: graph default
nodes:
  - name: classify
    model: vertex/gemini-2.5-flash   # Level 1: per-node override (highest priority)
  - name: generate
    # no model -> resolves to graph default (openai/gpt-4o)
```
Secret references resolve through the same chain: `node.model_secret_ref` → `config.default_model_secret_ref` → `RouterConfig`.

### Model Type Hierarchy
```
BaseModel (Identity: provider, model_name, model_key, _provider_info)
├── BaseLLM (Text generation: generate(), stream(), retry loop)
│   ├── OpenAILLM, AnthropicLLM, VertexLLM, GroqLLM, ...
│   └── FallbackModel (orchestrator: budget_usd, candidate sequencing)
└── BaseEmbeddings (Vector: embed_text(), embed_batch())
```

---

## Retry & Cost Governance

### Three-Tier Retry Hierarchy
```yaml
# contextunity.project.yaml:
policy:
  models:
    retry:                    # Tier 1: Global defaults
      max_attempts: 2
      backoff: exponential
    llm:
      retry:                  # Tier 2: Per-type override
        retry_on: [rate_limit, timeout, network, response_format]
        max_attempts: 3

# Per-node configuration inside graph templates:
nodes:
  - name: planner
    config:
      retry:                  # Tier 3: Per-node override (highest precedence)
        max_attempts: 3
        retry_on: [rate_limit, timeout, network, response_format]
```

### Error Taxonomy
| Error Exception | Retryable | Fallbackable | Trigger Mode |
|-----------------|-----------|--------------|--------------|
| `ConnectionError` / 5xx | ✅ | ✅ | `network` |
| `ModelTimeoutError` | ✅ | ✅ | `timeout` |
| `ModelRateLimitError` | ✅ | ✅ | `rate_limit` |
| `ModelResponseFormatError` | ✅ (opt-in) | ✅ | `response_format` |
| `ModelQuotaExhaustedError` | ❌ | ✅ | — |
| `ModelBudgetExceededError` | ❌ | ❌ (hard stop) | — |

### Cost Budget Guard (`budget_usd`)
Set `budget_usd` under the models policy to limit total consumption across all candidates (primary + retries + fallbacks). When the threshold is crossed, a `ModelBudgetExceededError` is raised, acting as a hard stop.
```yaml
policy:
  models:
    budget_usd: 0.50       # Hard cap per-node execution
    llm:
      default: openai/gpt-5-mini
      fallback: [vertex/gemini-2.5-flash]
```

---

## Recursive Language Models (RLM)

RLM wraps any base LLM with a REPL-like environment for processing massive contexts (50k+ items) without exhausting model context windows. The `rlm/` prefix triggers this execution wrapper. RLM is task-agnostic and is used for bulk deduplication, taxonomy matching, and large-scale sweeps.

### Direct Python API (Within Graph Nodes)
```python
model = model_registry.create_llm(
    "rlm/gpt-5-mini",
    config=config,
    environment="docker",         # local | docker | modal | prime
    verbose=True,
)

# RLM execution - data is passed as REPL variables, NOT formatted into the prompt
result = await model.generate(
    ModelRequest(
        system="You are a product matching expert...",
        parts=[TextPart(text=matching_prompt)],
        temperature=0.3,
        max_output_tokens=50000,
    ),
    custom_tools={
        "supplier_products": supplier_list,  # 50k items loaded as Python variable
        "site_products": site_list,          # 10k items loaded as Python variable
    },
)
```

### RLM Tool binding in YAML templates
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

---

## Graph Registration & Model Injection

All LangGraphs must be defined using the **Factory + Strict Config** pattern. Do not reference raw config dictionaries inside graph nodes.

1. **Pydantic Configuration**: Define a strict `BaseModel` for the graph parameters (validating provider keys, retry limits, etc.).
2. **Node Factories (Closures)**: Implement closures to inject parameters during compilation:
   ```python
   def make_enrich_node(model_key: str):
       async def enrich_node(state: State) -> dict:
           model = model_registry.create_llm(model_key)
           ...
           return {"enriched_data": ...}
       return enrich_node
   ```
3. **Compilation**: The builder accepts a configuration model, spawns the closures, and returns the compiled state machine.

---

## Plugin System

Plugins extend Router capabilities (tools, providers, connectors, transformers) dynamically without modifying core codebase files. While manifests describe *what graphs to run*, plugins define *what capabilities are available*.

### Loading Flow
1. Router scans paths listed in `[plugins].paths` settings config.
2. Parses and validates `plugin.yaml` via the `PluginManifest` schema.
3. Checks compatibility limits.
4. Initializes a `PluginContext` scoped to the declared capabilities list.
5. Loads the plugin `entry_point`, executing `on_load(ctx)`.

### Capability Enforcement
`PluginContext` checks every registration call against the declared capability permissions.
```python
# If plugin yaml declares only [tools], this will raise an error:
ctx.register_graph("my-graph", builder)  # -> PermissionError: lacks 'graphs' capability
```

### Capability Map
| Capability Name | Registration Method | Description |
|-----------------|---------------------|-------------|
| `tools` | `ctx.register_tool(instance)` | Registers function-calling tools. |
| `providers` | `ctx.register_provider(name, cls)` | Registers custom LLM providers. |
| `connectors` | `ctx.register_connector(name, cls)` | Registers external database/API connectors. |
| `transformers` | `ctx.register_transformer(name, cls)` | Registers pipeline data transformers. |
| `graphs` | `ctx.register_graph(name, builder)` | Registers custom LangGraph agents. |

---

## Security & Privacy Integration

### Token as Single Point of Truth (SPOT)
Identity variables (`user_id`, `tenant_id`) are **never** present in request payloads. The gRPC middleware extracts them exclusively from the validated `ContextToken` envelope.

### SecureNode Wrapping
Every compiled graph node is wrapped by `make_secure_node()` which executes the following steps:
1. Extract the `ContextToken` from the current graph state.
2. Verify token scopes against the node's `required_scopes` metadata.
3. Attenuate (scope-down) token scopes to prevent escalation.
4. Execute node logic using the attenuated token.
5. Wrap any exceptions in a typed `PlatformServiceError` boundary.

### Worker Callbacks (ExecuteNode)
Temporal workers executing remote jobs can offload single node executions back to the Router over gRPC using `ExecuteNode`. To ensure security:
1. Graph manifests must explicitly expose individual safe nodes in the `router_callbacks` manifest list:
   ```yaml
   router_callbacks: ["my_node_name"]
   ```
2. The caller token must have the `router:execute_node` scope and a valid `project_id` binding.
3. The node configuration is validated against the exact compilation snapshot cached in Redis.

### Three-Layer Registration Security
To register a dynamic graph or tool, the caller must pass three layers:
| Layer | Verification | Execution |
|-------|--------------|-----------|
| **Layer A** | Tenant Verification | Target `project_id` must reside inside `token.allowed_tenants`. |
| **Layer B** | Scope Verification | Token must possess `tools:register:{project_id}` scope. |
| **Layer C** | Ownership Check | Redis database ownership records must match the project context. |

### SecureTool
Every registered tool is wrapped in `SecureTool` with `bound_tenant` enforcement. Tools require `tool:{name}` permission.

### Shield Pre-LLM Guard
Dispatcher calls `self._guard.check_input()` before every LLM call. Uses SPOT pattern — end-user token propagated to Shield.

---

## Configuration Settings

The Router is configured using the following environment variables (mapped to the `RouterConfig` Pydantic schema):

| Environment Variable | Default Value | Description |
|----------------------|---------------|-------------|
| `ROUTER_PORT` | `50050` | Port for the gRPC service daemon. |
| `REDIS_URL` | `redis://localhost:6379/0` | Key-value cache and service registry. |
| `CU_ROUTER_DEFAULT_LLM` | `openai/gpt-5-mini` | The default fallback LLM model. |
| `CU_ROUTER_FALLBACK_LLMS`| — | Comma-separated list of fallback models. |
| `CU_BRAIN_GRPC_URL` | `localhost:50051` | gRPC address for the Brain service. |
| `CU_SHIELD_GRPC_URL` | `localhost:50053` | gRPC address for the Shield firewall service. |

---

## Golden Paths & Runbooks

### Adding a New LLM Provider
1. Create a module under `modules/models/llm/newprovider.py` implementing `BaseLLM`.
2. Implement `_generate()` and `_stream()`. Call `super().__init__(provider="newprovider", model_name=name)` to auto-bind metadata.
3. Set `max_retries=0` in the vendor SDK (since `BaseLLM` handles retry backoff natively).
4. Map SDK exceptions to standard exceptions (`ModelRateLimitError`, `ModelQuotaExhaustedError`).
5. Register the provider class in `BUILTIN_LLMS` inside `modules/models/registry.py`.
6. Add unit tests under `tests/unit/test_newprovider_llm.py`.

### Adding a Graph Template
1. Create a YAML template file under `cortex/templates/my_template.yaml`.
2. Define nodes specifying their `type` (llm, agent, tool, or embeddings) and `tool_binding` reference.
3. Map node edges using the `from_node` and `to_node` v1alpha6 formatting rules.
4. Register the builder function mapping in the `builtin_graphs` dictionary inside `dispatcher.py`.
5. Write validation tests verifying template compilation.

### Adding a Platform Tool
1. Write the tool executor: `async def _my_executor(state: dict, config: MyConfig) -> dict`.
2. Define a frozen Pydantic config model `class MyConfig(BaseModel, frozen=True)` with `extra="forbid"`.
3. Register the tool in `platform_tools/` setting its `required_scopes=["router:execute"]`.
4. Wrap executor exceptions in `PlatformServiceError`.

### Writing a Plugin
1. Create a folder under the plugin search path.
2. Define a `plugin.yaml` specifying name, version, and the declared capabilities.
3. Write `plugin.py` exposing `def on_load(ctx: PluginContext) -> None`.
4. Register components through the context instance.

### Adding a Federated Toolkit
1. Subclass `FederatedToolkit` from `contextunity.core.sdk.toolkit`.
2. Decorate target async methods with `@tool(timeout=x, retries=y)`.
3. Access bi-directional execution context variables inside methods using `self.ctx`.
4. Hook the toolkit into `contextunity.project.yaml` under `router.toolkits`.
