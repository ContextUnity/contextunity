# Router Service Architecture

ContextRouter is the reasoning, routing, and tool coordination gateway of the ContextUnity ecosystem. It exposes gRPC and HTTP/REST endpoints to execute LangGraph agents, enforce compliance, and dispatch tools.

**Agent operations checklist:** [services/router/AGENTS.md](../../services/router/AGENTS.md) (commands, import rules, invariants).
**Registration & tenants:** [project-tenant-registration.md](./project-tenant-registration.md).
**Payload layers:** [type-boundaries.md](./type-boundaries.md).

## Directory Layout

```
services/router/src/contextunity/router/
├── langchain_boundaries.py        # LangChain/LangGraph vendor boundary (package root, not service/)
├── cortex/
│   ├── compiler/                  # ⭐ Graph Compiler Engine
│   │   ├── builder.py             # build_from_template(), build_local_graph()
│   │   ├── template_loader.py     # YAML -> TemplateDefinition Pydantic models
│   │   ├── platform_registry.py   # PlatformToolRegistry singleton
│   │   ├── node_factory.py        # Node dispatch; federated_tool_map resolution
│   │   ├── state_routing.py       # dynamic bucket I/O for node executors
│   │   ├── validation.py          # DAG validation, binding namespaces, cycles
│   │   ├── topology.py            # Edge auto-completion
│   │   ├── node_executors/        # agent, federated, llm, platform
│   │   ├── platform_tools/        # Platform tool bindings (router_*, brain_*, …)
│   │   └── templates/             # YAML templates (gardener, enricher, RAG, etc.)
│   ├── dispatcher_agent/          # Dispatcher LangGraph (security, tools, trace)
│   ├── privacy/                   # PII masking (MappingStore, anonymizer, rules)
│   ├── subagents/                 # Sub-agent execution (orchestrator, spawner)
│   ├── services/                  # GraphService, RedisCheckpointSaver, dispatcher runtime
│   │   ├── graph/                 # local + postgres graph backends
│   │   ├── dispatcher.py          # DispatcherService (import directly — not via services/__init__)
│   │   └── redis_saver.py
│   ├── checkpoint_guards.py       # LangGraph checkpoint tuple validation
│   ├── graph_boundary.py          # Narrow LangGraph Protocol surfaces
│   ├── types.py                   # GraphState, merge_graph_state_update, reducers
│   ├── tenant_scope.py
│   ├── dispatcher.py              # Built-in graph name → template mapping
│   ├── secure_node.py             # make_secure_node() wrapper
│   └── builder.py                 # Imperative/legacy graph builder
│
├── modules/
│   ├── models/                    # Model registry & LLM providers
│   ├── observability/             # Langfuse, BrainAutoTracer, astream_tracer_replay
│   ├── retrieval/rag/             # RAG pipeline implementation
│   ├── providers/storage/         # Storage providers (postgres, brain, gcs)
│   └── tools/                     # Core tool registry (brain memory, security, privacy)
│
├── service/                       # gRPC service layer (explicit submodule imports)
│   ├── registration_redis.py      # Redis SSOT read/write (:hash)
│   ├── registration_projection.py # Bundle → RegisteredProjectConfig (lossy restore)
│   ├── registration_auth.py       # Three-layer registration authentication
│   ├── dispatcher_service.py      # gRPC DispatcherService façade
│   ├── server.py                  # gRPC server entry point
│   ├── payloads.py                # gRPC request/response mappings
│   └── mixins/
│       ├── persistence.py         # restore_registrations() on startup
│       └── execution/             # StreamAgent, ExecuteAgent, dispatcher execution
│
├── api/                           # REST API layer (FastAPI)
├── core/                          # RouterConfig, plugins, graph registry
└── cli/                           # contextrouter (legacy; see cli/README.md)
```

## Import boundaries

Router has a historically tight import graph between **gRPC `service/`**, **cortex compiler**, and **checkpoint** code. Follow these rules to avoid cycles:

| Package / module | Rule |
|------------------|------|
| `service/__init__.py` | Empty barrel — import `service.dispatcher_service`, `service.mixins.execution.agent`, etc. explicitly. |
| `cortex.services` (`__init__.py`) | Exports **only** `GraphService` / `get_graph_service`. Import `DispatcherService` and `get_dispatcher_service` from `cortex.services.dispatcher`. |
| `cortex.services` | **No** `__getattr__` lazy re-exports (that hid a cycle while `redis_saver` / graph modules loaded). |
| `langchain_boundaries.py` | Lives at router package root so tools/modules never import the gRPC `service` barrel to call LangChain. |
| `import contextunity.router` | May use `__getattr__` for CLI-lightweight lazy exports (`stream_agent`, `get_dispatcher_service`, Langfuse helpers) — separate concern from `cortex.services`. |
| Platform tools | Must not import domain packages (`commerce/`, etc.). |

## Project registration & tenant scope

See **[project-tenant-registration.md](./project-tenant-registration.md)** for the authoritative contract:

- `project_id` = identity and owner; `allowed_tenants` = security scope (full set on SDK identity and bootstrap tokens)
- **IntrospectRegistrations** is project-scoped via `router:introspect:{project_id}`, `tools:register:{project_id}`, or `admin:all` — **not** via `allowed_tenants` membership
- Federated tools are graph-scoped; Redis SSOT is `router:registrations:{project_id}` (+ `:hash`)

### Registration implementation map

| Concern | Module |
|---------|--------|
| Redis persistence | `service/registration_redis.py` |
| Startup restore → in-memory registry | `service/mixins/persistence.py` |
| Compiler-ready projection | `service/registration_projection.py` (malformed tool rows skipped with **warning** — lossy restore; re-register if tool lists look incomplete) |
| Hash idempotency (H12) | Hash match → skip full re-register after restoring in-memory graph/tool state from `router:registrations:{project_id}` if needed |

### Streaming trace (View ↔ Router)

- **StreamAgent:** `graph.astream_events` v2 replayed into `BrainAutoTracer` via `modules/observability/astream_tracer_replay.py` (callbacks alone are unreliable on the stream path)
- **InvokeAgent:** LangChain callbacks on the invoke path
- **StreamDispatcher / ExecuteDispatcher:** `BrainAutoTracer` in `DispatcherService._build_config` (`cortex/services/dispatcher.py`); thread id = `session_id`
- **Progress/final SSE:** `sanitize_for_struct` in `service/mixins/execution/agent.py`

Active migration plan: `planner/plans/active/H-platform-manifest-v1alpha8-config-shape.md`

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

**Federated execution is not a fifth node type.** Tool nodes (and agent `tools:` lists) resolve bindings through:

- `federated:` namespace in `tool_binding` (validated in `validation.py`)
- `ProjectManifest.federated_tool_map` — logical alias → concrete federated tool name (`node_factory._resolve_binding`, `_resolve_manifest_tool_name`)
- Executor: `node_executors/federated.py` (BiDi stream back to consumer project)

Federated **soft-skip** on upstream errors must return structured state via `_federated_skip_update()` — sets `_last_node`, merges `intermediate_results`, and records `__skipped__`; do not return an empty `{}`. Tool-specific required arguments are validated by the project-side federated handler. Platform nodes should publish `intermediate_results` on returns for the same traceability.

State I/O for executors uses `state_routing.read_state_input` / `write_state_output` (`dynamic` bucket plus reducer-managed top-level keys in `STATE_TOP_LEVEL_KEYS`). The helper `should_continue` in `state_routing.py` is unused by compiled templates today; routing is edge-driven.

### Template structure (v1alpha8)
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
| **SQL analytics** | `sql_planner.py`, `sql_validate.py`, `sql_verifier.py`, `sql_visualizer.py` | Platform bindings for planning, syntax validation, verification, and visualization. SQL execution is a `federated:*` project tool over BiDi. |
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

## Graph state, checkpoints, and typing boundaries

### State merge (`cortex/types.py`)

- `merge_graph_state_update` shallow-merges dict keys in `GRAPH_MERGE_DICT_KEYS` (`intermediate_results`, `dynamic`)
- `_steps` is last-write-wins per streamed chunk
- `is_graph_state` narrows injected dicts at platform boundaries (`is_object_dict` — honest runtime guard, not per-key TypedDict proof)
- `_merge_langgraph_messages` wraps LangGraph `add_messages` with typed `BaseMessage` lists

### Checkpoints (`cortex/checkpoint_guards.py`, `cortex/services/redis_saver.py`)

LangGraph checkpoint tuples (pending writes, metadata) are validated with structural `match` / `TypeGuard` before Redis persistence — no `cast()` at the boundary.

### SQLite / Postgres row boundaries

`fetchone()` results are `object` until validated. Examples:

- `privacy/masking/store.py` — single-column rows accept `(str(),)` for tokens or `(bytes(),)` for ciphertext
- `cortex/services/graph/postgres.py` — fact rows validated before graph hydration

### Typing policy (router `src/`)

Align with [type-boundaries.md](./type-boundaries.md) and `services/router/AGENTS.md`:

- No `cast()`, `Any`, or `# type: ignore` for boundary fixes
- gRPC execution payloads: L3 at wire; coerce once to L4 (`GraphRunConfigInput`, `RegisteredProjectConfig`) at ingress
- LangChain vendor calls centralized in `langchain_boundaries.py`; LangGraph construction surfaces in `graph_boundary.py`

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
1. Resolve the active `ContextToken` from the Router context.
2. Resolve node scopes, tenant scope, prompt-integrity policy, and PII policy.
3. Attenuate the node token to the minimum required permissions and tenant set.
4. Execute node logic using the attenuated token.
5. Dispatch node start/end telemetry and restore the caller token even on failure.
6. When `router.yml: memory.synapse_post_node_recording_enabled=true`, record bounded BrainSynapse execution evidence after node completion: `success`, `fault_class`, duration, content hash, graph/node identifiers, and idempotency metadata. This evidence is neutral by default; final outcome/Q reward replay belongs to the Event Journal phase.

Post-node recording is a Router side effect owned by the secure-node boundary, not a synthetic graph node. If the Brain write fails, Router writes `router.node.execution_synapse_write_failed` to DLQ-0 and preserves the original node result or exception.

### Worker Callbacks (ExecuteNode)
Temporal workers executing remote jobs can offload single node executions back to the Router over gRPC using `ExecuteNode`. To ensure security:
1. Graph manifests must explicitly expose individual safe nodes in the `router_callbacks` manifest list:
   ```yaml
   router_callbacks: ["my_node_name"]
   ```
2. The caller token must have the `router:execute_node` scope and a valid `project_id` binding.
3. The node configuration is validated against the exact compilation snapshot cached in Redis.

### Introspection (post-registration)

Listing registered projects/graphs uses **project-scoped permissions** (`router:introspect:{project_id}`, `tools:register:{project_id}`, or `admin:all`) — not membership in `allowed_tenants`. Implementation: `service/mixins/introspection.py`.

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
3. Map node edges using the `from_node` and `to_node` v1alpha8 formatting rules.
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
