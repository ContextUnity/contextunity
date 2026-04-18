# Unified Graph Compiler — Production Readiness

**Initiative**: services/router → unified manifest-driven graph architecture
**Priority**: High
**Status**: 🟢 Done (all phases complete — deferred items moved to owning plans)

**Master Plan:** [Unified Graph Architecture](./high_unified_graph_architecture.md) — Coordination roadmap

**Related Plans:**
- [Commerce: Manifest Integration](../_extensions/commerce/high_manifest_integration.md) — Blocked by this plan
- [News Engine: Manifest Integration](../_extensions/news_engine/high_manifest_integration.md) — Blocked by this plan
- [Router: Declarative YAML Plugin Architecture](./high_router_plugin_system.md) — Plugin system providing graph capabilities
- [Unified Project Manifest](../_platform/done/unified_project_manifest.md) — Canonical project connection contract
- [Brain: Flat Memory Architecture](../brain/high_flat_memory_architecture.md) — Memory infrastructure for `pipeline: memory` and experience-based learning

**Absorbed:** ~~mid_rag_manifest_migration.md~~ — RAG template content inlined into Phase 4–5 below

## 1. Context & Goal

Router already has `compiler/builder.py` — a manifest graph compiler that builds LangGraph `StateGraph` from declarative YAML `nodes` and `edges`. However, it's currently a minimal implementation with **mock executors** and a rigid state schema. All other graphs (RAG, sql_analytics, commerce, news_engine) are written as imperative Python code with direct Router internal imports.

**Goal**: Make `compiler/builder.py` the **single graph compiler** for the entire Router. All graphs — RAG, sql_analytics, commerce, news_engine — become manifest configurations compiled by the same engine. Then unify RAG and SQL Analytics into a single `retrieval_augmented` template with pluggable data sources.

**Rationale**:
- Graphs are configuration, not code. Each node is: "call LLM with prompt" or "call tool with args"
- Router provides **modules** (model_registry, Brain client, retrieval pipeline, Shield). Graphs compose these modules declaratively
- One compiler reduces maintenance surface, ensures consistency, enables template-based customization
- Extensions (commerce, news_engine) can integrate without importing Router internals
- Consumer projects can fine-tune graph behavior entirely through manifest config
- RAG and SQL Analytics are the same pattern (understand → fetch → synthesize → verify → format) with different data sources

**End state**: 

```
compiler/builder.py compiles ALL graphs from manifest:

  type: llm            → model_registry.create_llm() → real LLM call
  type: federated      → BiDi stream → execution in consumer project
  type: platform       → platform service (Brain, Shield, Zero, Worker)

One universal template (retrieval_augmented) with pluggable data sources replaces
separate rag_retrieval and sql_analytics templates.
```

## 2. Node Type Taxonomy

### `type: llm` — LLM Invocation
Uses `model_registry.create_llm()` to call a language model. The workhorse node.

```yaml
- name: classifier
  type: llm
  model: openai/gpt-5-mini
  model_secret_ref: CU_ROUTER_CLASSIFIER_KEY    # Shield secret resolution
  prompt_ref: gardener_classify                  # resolved from config
  response_format: json                          # structured output
  config:
    temperature: 0.1
    max_tokens: 2000
    reasoning_effort: low                        # provider-specific
    state_input_key: products                    # which state key to read
    state_output_key: classification_results     # where to write results
```

### `type: federated` — Federated Execution (BiDi)
Executes a tool in the consumer project's process via BiDi gRPC stream. Router never sees the actual data — zero-knowledge execution.

```yaml
- name: fetch_products
  type: federated
  tool_binding: export_products_for_normalization    # registered by project
  config:
    timeout: 60
    state_input_key: query_params       # what to pass as tool args
    state_output_key: products          # where to store results
```

### `type: platform` — Platform Service Call
Executes a call to a ContextUnity platform service (Brain, Shield, Zero, Worker) via gRPC from within the Router process. Each platform tool maps to a specific gRPC RPC and has its own validated config schema. The `tool_binding` prefix determines the target service.

```yaml
# Knowledge search (Brain)
- name: search_knowledge
  type: platform
  tool_binding: brain_search
  config:
    top_k: 10
    similarity_threshold: 0.7
    collection: default
    rerank: true
    rerank_model: cohere/rerank-v3.5
    state_input_key: query
    state_output_key: retrieved_documents

# Durable workflow (Worker)
- name: batch_import
  type: platform
  tool_binding: worker_start_workflow
  config:
    workflow_type: gardener_batch
    task_queue: ${tenant_id}-tasks
    timeout: 300
    state_input_key: products
    state_output_key: workflow_result

# Sandboxed code execution (Worker)
- name: custom_transform
  type: platform
  tool_binding: worker_execute_code
  config:
    language: python
    timeout: 30
    state_input_key: raw_data
    state_output_key: transformed_data
```

### `pii_masking` — Zero Service Integration (per-node)
Not a separate node type — an annotation on any `llm` node. When `pii_masking: true`, the compiler wraps the node to:
1. **Pre-LLM**: Call `Zero.Anonymize()` on the input (replaces PII with tokens)
2. **LLM execution**: LLM sees anonymized text only
3. **Post-LLM**: Call `Zero.Deanonymize()` on the output (restores real values)

```yaml
- name: medical_generator
  type: llm
  model: openai/gpt-5-mini
  pii_masking: true                           # ← Zero.Anonymize/Deanonymize
  prompt_ref: generate_medical_report
  config:
    state_input_key: patient_context           # Contains PII → anonymized before LLM
    state_output_key: report                   # Deanonymized after LLM
```

Token scopes granted: `zero:anonymize`, `zero:deanonymize`, `zero:check_pii`. Already implemented in `make_secure_node()`.

**Compiler validation**: If any node declares `pii_masking: true` but the project manifest has `services.zero.enabled: false` (or zero is absent), the compiler rejects the manifest at registration time with an explicit error. Fail-closed — no silent fallback to unmasked execution.

#### Platform Tool Catalog

**ContextBrain** (Knowledge & Memory):

| Tool Binding | gRPC RPC | Config Parameters | Token scope |
|:------------|:---------|:-----------------|:------------|
| `brain_search` | Brain vector search | `top_k`, `similarity_threshold`, `collection`, `rerank`, `rerank_model`, `filter_metadata` | `brain:read` |
| `brain_memory_read` | Brain episodic read | `last_n`, `memory_scope` (conversation / session / global) | `memory:read` |
| `brain_memory_write` | Brain episodic write | `memory_scope`, `ttl` | `memory:write` |
| `brain_kg_query` | Brain KG query | `entity`, `direction` (outgoing / incoming / both), `depth` | `brain:read` |
| `brain_upsert` | Brain document upsert | `collection`, `metadata_schema` | `brain:write` |

**ContextShield** (Security & Policy):

| Tool Binding | gRPC RPC | Config Parameters | Token scope |
|:------------|:---------|:-----------------|:------------|
| `shield_scan` | `Shield.Scan` | `categories` (toxicity / violence / hate_speech) | `shield:scan` |
| `shield_evaluate_policy` | `Shield.EvaluatePolicy` | `policy_ref`, `action` (validate / classify / redact) | `shield:policy` |
| `shield_check_compliance` | `Shield.CheckCompliance` | `regulation` (gdpr / hipaa / ccpa), `data_types` | `shield:compliance` |
| `shield_record_audit` | `Shield.RecordAudit` | `event_type`, `severity` | `shield:audit` |
| `shield_encrypt` | `Shield.Encrypt` | `algorithm`, `key_ref` | `shield:crypto` |
| `shield_decrypt` | `Shield.Decrypt` | `key_ref` | `shield:crypto` |

**ContextZero** (Privacy & PII):

| Tool Binding | gRPC RPC | Config Parameters | Token scope |
|:------------|:---------|:-----------------|:------------|
| `zero_anonymize` | `Zero.Anonymize` | `entity_types` (name / address / phone / email), `strategy` (mask / hash / synthetic) | `zero:anonymize` |
| `zero_deanonymize` | `Zero.Deanonymize` | `session_id` | `zero:deanonymize` |
| `zero_scan_pii` | `Zero.ScanPII` | `sensitivity_threshold`, `entity_types` | `zero:check_pii` |
| `zero_process_prompt` | `Zero.ProcessPrompt` | `mode` (anonymize / redact / synthetic), `preserve_format` | `zero:anonymize` |

**ContextWorker** (Execution & Durability):

| Tool Binding | gRPC RPC | Config Parameters | Token scope |
|:------------|:---------|:-----------------|:------------|
| `worker_start_workflow` | `Worker.StartWorkflow` | `workflow_type`, `task_queue`, `timeout`, `args` | `worker:execute` |
| `worker_get_status` | `Worker.GetTaskStatus` | `workflow_id` | `worker:read` |
| `worker_execute_code` | `Worker.ExecuteCode` | `code`, `language`, `timeout` | `worker:execute` |
| `worker_register_schedules` | `Worker.RegisterSchedules` | `schedules[]`, `project_id` | `worker:execute` |

**Text Utilities** (Router-internal, no gRPC):

| Tool Binding | Module | Config Parameters | Token scope |
|:------------|:-------|:-----------------|:------------|
| `language_tool` | `modules.text` | `language` (uk / en), `rules` (grammar / spelling / style), `auto_fix` | — (local) |

**ContextRouter** (Router-internal capabilities — RAG, SQL, News, Commerce):

Router's own domain capabilities, registered as platform tools. Each wraps existing node business logic (taxonomy enrichment, citation formatting, JSON parsing, retrieval pipeline, etc.) behind a validated config schema. Projects compose these capabilities via YAML templates.

| Tool Binding | Source | Config Parameters | Token scope |
|:------------|:-------|:-----------------|:------------|
| `router_extract_query` | `rag_retrieval/extract.py` | — | `router:execute` |
| `router_detect_intent` | `rag_retrieval/intent.py` | `model`, `temperature` | `router:execute` |
| `router_retrieve` | `rag_retrieval/retrieve.py` | `top_k`, `rerank` | `router:execute`, `brain:read` |
| `router_ground` | `rag_retrieval/grounding.py` | `model` | `router:execute` |
| `router_generate` | `rag_retrieval/generate.py` | `model`, `temperature`, `max_tokens` | `router:execute` |
| `router_reflect` | `rag_retrieval/reflect.py` | `model` | `router:execute` |
| `router_suggest` | `rag_retrieval/suggest.py` | — | `router:execute` |
| `router_no_results` | `rag_retrieval/no_results.py` | `model` | `router:execute` |
| `router_sql_plan` | `sql_analytics/nodes.py` | `model`, `pii_masking` | `router:execute` |
| `router_sql_verify` | `sql_analytics/nodes.py` | `model`, `pii_masking` | `router:execute` |
| `router_sql_visualize` | `sql_analytics/nodes.py` | `model`, `pii_masking` | `router:execute` |

Future (extension migration): `router_harvest`, `router_generate_article`, `router_classify_product`, `router_enrich_product`, `router_generate_description`.

**Override model**: Each `router_*` tool has **builtin defaults** (prompt, model, temperature, etc.) embedded in the node implementation. Projects override any config parameter via the manifest `overrides:` section. The 3-level hierarchy (Phase 3) resolves: `manifest override → template default → Router builtin`. Prompts are signed for integrity at bootstrap (see [Security Model — Prompt Integrity](./done/high_security_mitigation.md)).

Each platform tool is a **registered capability** with a validated config schema. Router validates config at manifest registration time — if a project requests `brain_search` with invalid `top_k`, registration fails with a clear error. Token scopes are attenuated automatically by `make_secure_node()`.

New platform tools are added by:
1. Implementing the executor function in the appropriate Router module
2. Registering it in the `PlatformToolRegistry` with its config schema and required token scope
3. No graph code changes needed — the compiler discovers it automatically

### 2.2 Worker ↔ Router Callback Pattern

When a graph node delegates work to Worker (`worker_start_workflow`), the Worker workflow may itself need LLM capabilities. Worker does **not** have its own LLM provider — it calls back Router via gRPC.

**Principle**: Router = LLM orchestration monopoly. Worker = durable execution + compute isolation.

```
Graph execution (Router)
    │
    ▼
[platform: worker_start_workflow]
    │ gRPC: Worker.StartWorkflow(workflow_type, token)
    │
┌───┴──────────────────────────────────────┐
│  Temporal Workflow (Worker process)        │
│                                           │
│  for item in batch:                       │
│    ┌────────────────────────────────────┐ │
│    │ gRPC: Router.ExecuteNode(          │ │  ← callback
│    │   node_config: {type: llm, ...},   │ │
│    │   state: {item_data},              │ │
│    │   token: attenuated                │ │
│    │ ) → result                         │ │
│    └────────────────────────────────────┘ │
│    checkpoint(item.id, result)            │  ← Temporal persistence
│                                           │
│  return aggregated_results                │
└───┬──────────────────────────────────────┘
    │
    ▼ results → state["workflow_result"]
[next node in Router graph]
```

**Router.ExecuteNode gRPC endpoint** (new):
- Accepts: `node_config` (same schema as manifest node), `state` (input data), `token`
- Validates: token scope, tenant isolation, node config schema
- Executes: single node through the same compiler pipeline (`make_llm_node` / `make_platform_node`)
- Returns: node output
- **Security**: token must have `router:execute_node` scope. Worker requests are treated as internal — same `make_secure_node()` wrapping applies.

**Three execution tiers** (when to use which):

| Tier | Node type | Use case | Durability | LLM calls |
|:-----|:---------|:---------|:-----------|:----------|
| **Synchronous** | `type: llm` | Single LLM call within graph | None (in-request) | Router direct |
| **Sandbox** | `type: platform` / `worker_execute_code` | Data transform, aggregation | None (fire-and-forget) | None (pure compute) |
| **Durable** | `type: platform` / `worker_start_workflow` | Batch LLM, long-running, retryable | Temporal checkpointing | Worker → Router callback |

**Token flow for callbacks**:
1. Graph node gets attenuated token: `worker:execute`
2. Worker receives this token, further attenuates for callback: `router:execute_node` + original tenant binding
3. Router validates callback token — ensures it was issued by this Router instance (provenance chain)
4. Each callback LLM call is rate-limited under the original tenant's quotas

## 3. Config Architecture

### Three-level config hierarchy

```yaml
router:
  graph:
    template: retrieval_augmented    # Built-in template (expands to nodes/edges)

    # Level 1: Graph-wide defaults
    config:
      max_retries: 2
      timeout: 300
      default_model: openai/gpt-5-mini
      default_model_secret_ref: CU_ROUTER_DEFAULT_KEY

    # Level 2: Per-node definitions (inline or from template)
    nodes:
      - name: generator
        type: llm
        model: anthropic/claude-sonnet-4-20250514    # overrides default_model
        prompt_ref: custom_generate_prompt
        config:                              # Level 3: Per-node config
          temperature: 0.7
          max_tokens: 4000
          state_input_key: context
          state_output_key: response

    # Level 2: Edge definitions (inline or from template)
    edges:
      - from: __start__
        to: intent_classifier
      - from: generator
        to: __end__
```

### Config resolution order

```
Per-node config  →  Graph-wide config  →  Template defaults  →  Router defaults
(most specific)                                                  (least specific)
```

Example: `model` resolution:
1. Node specifies `model: anthropic/claude-sonnet-4-20250514` → use it
2. Node doesn't specify model → check `config.default_model`
3. No default_model → check template default
4. No template → Router global default from `RouterConfig`

### Template override mechanism

Built-in templates expand to full node/edge definitions. Consumer projects can override individual nodes **without redefining the entire graph**:

```yaml
router:
  graph:
    template: retrieval_augmented
    overrides:
      # Override only the generator node — keep everything else from template
      generator:
        model: anthropic/claude-sonnet-4-20250514
        config:
          temperature: 0.9
      # Override retriever config
      retriever:
        config:
          top_k: 20
          rerank: false
```

The compiler:
1. Loads the template's default nodes/edges
2. Applies overrides (deep merge per-node)
3. Compiles the merged result

### State routing config

Every node defines how it reads from and writes to state:

```yaml
config:
  state_input_key: products           # read state["products"] as input
  state_output_key: results           # write output to state["results"]
  state_input_mapping:                # or fine-grained mapping
    query: "state.user_query"
    context: "state.retrieved_docs"
  state_append: true                  # append to list vs replace
```

This replaces hardcoded `CustomGraphState` keys. State becomes a generic dict with keys defined by the manifest.

## 4. Template Evolution: Separate → Unified

### Phase A (current plan): Separate templates

Initially, RAG and SQL Analytics migrate as separate templates to validate the compiler:

**`rag_retrieval` template:**
```
intent(llm) → retrieve(internal:brain_search) → ground(llm)
  → generate(llm) → reflect(llm) → [retry | done]
  → suggest(llm) → memory_save(internal:brain_memory) → __end__
```

**`sql_analytics` template:**
```
plan(llm) → execute(tool:federated_sql) → verify(llm)
  → [retry | success] → visualize(llm) → __end__
```

### Phase B (target state): Unified `retrieval_augmented`

Once separate templates work, merge into a single universal template with pluggable data sources.

**Key insight**: RAG and SQL Analytics are the same abstract pipeline:

```
understand_intent → fetch_data(source[]) → validate → synthesize → verify → format
```

| Step | RAG today | SQL today | Unified |
|:-----|:---------|:---------|:--------|
| Understand | intent classifier | SQL planner | **`intent_analyzer`** — determines which sources to query and how |
| Fetch | brain_search (vector) | execute_sql (federated) | **`data_sources[]`** — pluggable, parallel |
| Validate | grounding | query verification | **`validator`** — configurable per source type |
| Synthesize | — | — | **`synthesizer`** — merges results from multiple sources |
| Generate | generator | — | **`generator`** — produces final response |
| Verify | reflector | verifier | **`verifier`** — quality check with retry loop |
| Format | suggestion | visualizer | **`formatter`** — adaptive output (markdown / chart / table / JSON) |

#### Unified template manifest

```yaml
router:
  graph:
    template: retrieval_augmented

    # Pluggable data sources — agent decides which to query based on intent
    data_sources:
      - name: knowledge_base
        type: platform
        tool_binding: brain_search
        description: "Semantic search over project knowledge base"
        config:
          top_k: 10
          similarity_threshold: 0.7
          collection: default
          rerank: true

      - name: operational_data
        type: federated                    # federated — SQL runs in consumer project
        tool_binding: execute_sql
        description: "Query operational database for analytics"
        config:
          read_only: true
          max_rows: 500
          schema_description_ref: db_schema

      - name: product_catalog
        type: federated
        tool_binding: search_products
        description: "Search product catalog by filters"
        config:
          timeout: 30

      - name: knowledge_graph
        type: platform
        tool_binding: brain_kg_query
        description: "Entity relationship queries"
        config:
          depth: 2

    # Pipeline feature toggles
    pipeline:
      memory: true                    # conversation context (brain_memory_read/write)
      intent_classification: true     # determine which sources to query
      multi_source: true              # fan-out to multiple sources + synthesize
      reflection: true                # retry with refined query if insufficient
      verification: true              # verify response quality
      suggestions: true               # follow-up question suggestions
      visualization: auto             # auto | always | disabled | per_source

    # Output
    output:
      format: adaptive                # adaptive | markdown | json | structured
      include_sources: true           # cite which data sources contributed
      include_confidence: false       # show confidence scores
```

#### How multi-source works

1. **Intent analysis**: LLM determines which `data_sources` to query based on user message + source descriptions:
   ```
   User: "How many patients with diagnosis X visited last month, 
          and what does the protocol say about this diagnosis?"
   
   Agent intent: 
     → operational_data (SQL query for visit stats)
     → knowledge_base (protocol document search)
   ```

2. **Parallel fan-out**: Compiler generates a `Send()` fan-out to selected sources. Each source runs independently (federated SQL goes to project via BiDi, Brain search runs internally).

3. **Synthesize**: LLM receives results from all sources, merges into unified response. Handles cases where sources give conflicting information.

4. **Format**: Adapts output — tabular data gets table/chart formatting, text gets markdown, mixed gets both.

#### Fan-out/fan-in implementation

LangGraph natively supports this via `Send()`:
```python
# Compiler generates this from data_sources config
def route_to_sources(state):
    intent = state["intent"]
    selected = intent["selected_sources"]  # from intent_analyzer
    return [Send(source_name, state) for source_name in selected]
```

Each data source is a separate node. Results collected via `state_append: true` into `state["source_results"]`. Synthesizer reads all results.

#### Consumer project examples

**Only knowledge base (simple RAG):**
```yaml
data_sources:
  - name: docs
    type: platform
    tool_binding: brain_search
pipeline:
  multi_source: false
  visualization: disabled
```

**SQL + knowledge base (analytics + context):**
```yaml
data_sources:
  - name: database
    type: federated
    tool_binding: execute_sql
  - name: docs
    type: platform
    tool_binding: brain_search
pipeline:
  visualization: auto
```

**Full commerce integration (products + knowledge + federated catalog):**
```yaml
data_sources:
  - name: product_knowledge
    type: platform
    tool_binding: brain_search
    config:
      collection: products
  - name: catalog
    type: federated
    tool_binding: search_products
  - name: analytics
    type: federated
    tool_binding: execute_sql
pipeline:
  visualization: auto
  suggestions: true
```

## 5. Execution Steps (Embedded ToDo)

> [!CAUTION]
> **Security by Construction**: The compiler is physically incapable of producing an unsecured graph. `build_custom_graph()` wraps **every** node with `make_secure_node()` unconditionally — there is no code path, flag, or configuration that bypasses this. Token attenuation, provenance tracking, and prompt integrity verification are not opt-in features; they are structural properties of graph compilation. A graph or plugin that exists in the system is, by definition, secured.

### Phase 1: Core Node Executors
- [x] **1.1** `make_llm_node()` — real LLM call via `model_registry.create_llm()`. Config: model, prompt_ref, response_format, temperature, max_tokens, state_input_key, state_output_key. Token attenuated to `shield:secrets:read:{tenant}/api_keys/{ref}`.
- [x] **1.2** `make_federated_node()` — real federated tool call via `stream_executor_manager.execute()`. Config: tool_binding, timeout, state_input_key, state_output_key. Token attenuated to `tool:{binding}` with shortened TTL.
- [x] **1.3** `make_platform_node()` — platform service call. Dispatches to registered platform tool executor based on `tool_binding` prefix (`brain_*`, `shield_*`, `zero_*`, `worker_*`). Token attenuated to the tool's declared scope (e.g. `brain:read` for `brain_search`, `worker:execute` for `worker_start_workflow`). Config: per-tool validated schema.
- [x] **1.4** **AG-UI event emission**: All compiled node executors emit standard `BrainEvent` events — `node_start`/`node_end` in `secure_node.py` (wraps all nodes); `tool_start`/`tool_end`/`tool_error` in `federated.py` and `platform.py`; `llm_start`/`llm_end`/`llm_error` in `llm.py`. No new event types — reuse existing `BrainEvent` protocol. *(2026-04-16)*
- [x] **1.5** **Langfuse callback injection**: `agent.py` already passes `config["callbacks"]` to `graph.ainvoke()` and `graph.astream_events()` via `prepare_execution()`. Unified — no per-graph custom code. *(Already implemented)*
- [x] **1.6** **Zero session cleanup**: `agent.py` (ExecuteAgent + StreamAgent) and `node.py` (ExecuteNode) all have `cleanup_zero_session` in `finally` blocks checking `pii_masking` on project config. *(Already implemented)*
- [x] **1.7** **Error contracts per node type**: Define typed exception hierarchy — `LLMExecutionError`, `FederatedToolTimeout`, `PlatformServiceError` (all under `ContextUnityError`). All compiled node failures propagate as typed exceptions — never silently swallowed.
- [x] **1.8** **Security invariant test**: Assert that `build_custom_graph()` with ANY valid manifest always produces nodes wrapped by `make_secure_node()`. No unwrapped node can exist.
- [x] **1.9** Tests: RED → GREEN for each node type, including token attenuation verification, event emission, and error propagation.

**Cleanup note**: Legacy `make_tool_node()` removed. `type: tool` manifests now route through `make_federated_node()` (backward compatible). PinkPony-specific fields (`raw_items`, `posts`) removed from `CustomGraphState`.

### Phase 2: Platform Tool Registry
- [x] **2.1** Create `PlatformToolRegistry` — maps `tool_binding` → `(executor_fn, config_schema: BaseModel, required_scopes: list[str])`. Each registration includes its token scope.
- [x] **2.2** Register Brain tools (brain_search, brain_memory_read/write, brain_blackboard_write/read, brain_kg_query, brain_upsert).
- [x] **2.3** Register Shield tools (shield_scan, shield_evaluate_policy, shield_check_compliance, shield_record_audit, shield_encrypt, shield_decrypt).
- [x] **2.4** Register Zero tools (zero_anonymize, zero_deanonymize, zero_scan_pii, zero_process_prompt).
- [x] **2.5** Register Worker tools (worker_start_workflow, worker_get_status, worker_execute_code, worker_register_schedules).
- [x] **2.6** Register `language_tool` — text utilities (local, no gRPC). No token scope required.
- [x] **2.7** Implement `Router.ExecuteNode` gRPC endpoint — allows Worker workflows to call back Router for LLM execution (see §2.2). Scope: `router:execute_node`. *(Fixed in audit session 2026-04-16: broken lookup + bare exceptions → `_extract_graph_key()` + `ConfigurationError`/`SecurityError`)*
- [x] **2.8** Implement `router_callbacks` manifest support — workflow definitions can declare which Router node configs they're allowed to invoke. *(Fixed in audit: `_project_router_callbacks` dict persisted during `RegisterManifest`, fail-closed authorization in `ExecuteNode`)*
- [x] **2.9** Config validation at registration time — Pydantic schema enforcement with clear error messages. Fail-closed.
- [x] **2.10** Tests for each platform tool with config edge cases and token scope verification.
- [x] **2.11** **Proto: `Router.ExecuteNode` RPC** — add to `router.proto`. Rebuild stubs. *(Already present in `router.proto:112`)*

**Security DoD (Phase 2)**: ✅ Platform tool configs hardened with `frozen=True`, `extra="forbid"`, `Literal` constraints, regex validation on `key_ref`/`policy_ref`. All 16 models fully hardened.

### Phase 3: Config Resolution & State Routing
- [x] **3.1** Implement 3-level config hierarchy: per-node → graph-wide → Router defaults.
- [x] **3.2** Implement `state_input_key` / `state_output_key` routing — replace hardcoded `CustomGraphState`.
- [x] **3.3** State uses `dynamic: dict[str, Any]` in TypedDict — preserves LangGraph channel reducers.
- [x] **3.4** Implement `state_input_mapping` for fine-grained multi-key input to nodes.
- [x] **3.5** **Atomic graph hot reload**: Compile new graph first → swap in `graph_registry` only on success → deregister old only after swap.
- [x] **3.6** Tests for config resolution, state routing, validation, and atomic swap.
- [x] **3.7** Memory injection (pipeline: memory: true) — auto-injects `_memory_load`/`_memory_save` platform nodes.
- [x] **3.8** Cycle detection (DFS-based, rejects back-edges unless max_retries set).
- [x] **3.9** Provenance HMAC signing (per-graph structural identity).

**Security DoD (Phase 3)**: ✅ M1.4 (provenance HMAC). Memory depth fail-closed validation. `_memory_load`/`_memory_save` in RESERVED_NODE_NAMES. ExperienceLookupConfig/GraphPipelineConfig hardened.

### Phase 4: Template System (Separate Templates)

**Resolved decisions:**
- `_trace` node: platform node calling `brain_upsert` (same pattern as `_memory_save`)
- Prompt parameterization: `str.format_map()` with `ctx_` prefix convention (no Jinja2 dep)

#### 4.A Template Loader (TDD)
- [x] **4.1** RED: `load_template("rag_retrieval")` returns dict with `nodes`, `edges`, `defaults`, `config`
- [x] **4.2** RED: `load_template("nonexistent")` raises `ConfigurationError`
- [x] **4.3** GREEN: Create `compiler/template_loader.py`:
  - `TemplateDefinition` Pydantic model (`frozen=True`, `extra="forbid"`)
  - Template discovery via `importlib.resources` from `cortex/templates/{name}.yaml`
  - Schema validation at load time (fail-closed)
- [x] **4.4** RED: `TemplateDefinition` rejects extra fields, unknown node types, unbounded values
- [x] **4.5** GREEN: Pydantic models with full hardening (`TemplateNode`, `TemplateEdge`, `TemplateDefaults`, `TemplateConfig`)

#### 4.B Override Merge (TDD)
- [x] **4.6** RED: `merge_overrides(template, overrides)` replaces node config while keeping other nodes intact
- [x] **4.7** RED: Overrides for nonexistent nodes raise `ConfigurationError`
- [x] **4.8** RED: Override cannot change node `type` (security — prevents `platform` → `federated` escalation)
- [x] **4.9** GREEN: `merge_overrides()` with per-node deep merge, unknown node rejection, type lock

#### 4.C Builder Integration (TDD)
- [x] **4.10** RED: `build_from_template("rag_retrieval")` produces compiled graph
- [x] **4.11** GREEN: Integrate template expansion into `builder.py` (`build_from_template()` → load → merge → compile)
- [x] **4.12** RED: `_trace` terminal node auto-injected before `__end__` (6 tests)
- [x] **4.13** GREEN: `_trace` platform node injection (brain_upsert with `token_usage`, `timing_ms`, `tool_calls`, `security_flags`)
- [x] **4.14** ADD `_trace` to `RESERVED_NODE_NAMES`

#### 4.D RAG Template + Prompts
- [x] **4.15** Create `cortex/templates/` directory
- [x] **4.16** Create `rag_retrieval.yaml` (6 nodes, 8 edges — declarative equivalent of graph.py)
- [x] **4.17** Auto-discovery: RAG prompts registered from `cortex/prompting/` at module load time (9 built-in prompts)
- [x] **4.18** RED: `resolve_prompt_ref("rag_intent")` returns prompt string (7 tests)
- [x] **4.19** GREEN: Prompt resolver — registry lookup + `str.format_map()` with `ctx_` prefix + _SafeFormatMap fail-closed
- [x] **4.20** RED: Missing prompt → `ConfigurationError`, missing `ctx_` variable → `ConfigurationError`, non-ctx_ vars → blocked

#### 4.E Registration + Verification
- [x] **4.21** RED: `_register_graph()` with `template: "yaml:rag_retrieval"` succeeds (6 tests — routing, overrides, atomic safety)
- [x] **4.22** GREEN: Registration mixin routes `yaml:` prefix manifests through `build_from_template()` (atomic compile-first-then-swap)
- [x] **4.23** `uv run ruff check .` — zero warnings
- [x] **4.24** `uv run pytest services/router/tests/unit/ -x -q` — 512 passed
- [x] **4.25** Security audit: all Pydantic models `frozen=True` + `extra="forbid"` + `Literal`; node name regex; secret_ref traversal prevention; unsafe override key rejection; ValueError → ConfigurationError in registration
- [x] **4.26** Exception audit: no bare `except Exception` in new code; `ValueError` only inside Pydantic `field_validator` (correct pattern)

**✅ Phase 4 COMPLETE** — Template System fully operational.

**Security DoD (Phase 4)**: M3.4 (ManifestGraphSchema Pydantic), M8.1 (immutable node flag), M8.2 (mandatory edge flag), M8.3 (policy-enforced PII). See [Security Mitigation](./done/high_security_mitigation.md).

### Phase 5: Router Platform Tools + Internal Graph Migration

All domain node implementations (RAG, SQL) become `router_*` platform tools in `PlatformToolRegistry`. Each node's business logic (taxonomy enrichment, citation formatting, JSON parsing, retrieval pipeline, etc.) is preserved — only the graph wiring is replaced by YAML templates.

#### 5.A Registry Infrastructure (TDD)
- [x] **5.1** Add `"router_"` to `_KNOWN_PREFIXES` in `platform_registry.py`.
- [x] **5.2** Create `platform_tools/router.py` — register 8 RAG + 3 SQL node functions as `router_*` platform tools with Pydantic config schemas (`frozen=True`, `extra="forbid"`) and `router:execute` scope.
- [x] **5.3** Executor adapter: wrap existing `(state: AgentState) → dict` functions into `(state, validated_config) → dict` contract. Config overrides merged into state for backward compat.
- [x] **5.4** Tests: RED → GREEN for each router tool — registration, config validation, scope check, execution.

#### 5.B Template Migration (TDD)
- [x] **5.5** Update `rag_retrieval.yaml` to v2.0 — all 8 nodes `type: platform` with `tool_binding: router_*` and `output_mode: direct`. Added `output_mode` support to `make_platform_node()` for direct state mutation passthrough. Added `_SELF_HOSTED_PREFIXES` to `validation.py` for `router_`/`language_` tools.
- [x] **5.6** Create `sql_analytics.yaml` v1.0 + `platform_tools/router_sql.py` — 4 SQL nodes (`plan`, `execute_sql`, `verify`, `visualize`) as `router_sql_*` platform tools with retry loop edges. Separate file to respect 400-line limit.
- [x] **5.7** Confirm override mechanism: model swap, retrieval config change, prompt override, tool_binding swap. Security invariants verified: type escalation blocked, phantom node blocked, unsafe key rejected.
- [x] **5.8** Tests: 9 override tests + 8 template compilation + 2 direct output mode + 13 SQL template = 32 new tests. Total suite: 448 passed.

#### 5.C Wiring Cleanup ✅

- [x] **5.9** Dispatcher already routes through `build_from_template()` (done in Phase 5b).
- [x] **5.10** `_register_graph()` now uses YAML-first alias map (`_yaml_template_aliases`) for `rag_retrieval`, `sql_analytics`, `enricher`, `news_pipeline`, `rlm_bulk_matcher`. Imperative builders kept for `gardener`, `dispatcher`, `news_engine`.
- [x] **5.11** Imperative wiring files (`graph.py`, `routing.py`, `agents.py`, `builder.py`) already deleted in earlier phases.
- [x] **5.12** `BUILTIN_AGENTS` cleared — stale entries (pointing to deleted `rag_retrieval.agents`) removed.
- [x] **5.13** ~~View dashboard visibility~~ — Moved to [View: Autonomous Control Panel](../view/high_autonomous_control_panel.md). View service owns graph topology visualization.
- [x] **5.14** Full Router test suite passes: 517 tests, zero regressions.
- [x] **5.15** Architectural isolation verified.

#### 5.C.R Node Logic Relocation ✅

Node business logic files relocated from legacy `rag_retrieval/` and `sql_analytics/` directories to their canonical home alongside the platform tools that consume them:

**Relocated:**
- `rag_retrieval/{extract,intent,retrieve,grounding,generate,reflect,suggest,no_results,memory}.py` → `compiler/platform_tools/_impl/rag/`
- `sql_analytics/{helpers,pii,schemas,state}.py` + `sql_analytics/nodes/{planner,executor,verifier,visualizer,trace}.py` → `compiler/platform_tools/_impl/sql/`

**Cleanup:** Old `rag_retrieval/` and `sql_analytics/` directories deleted entirely (no backward-compat stubs). All relative imports converted to absolute. Docstring examples updated.

**Import updates:** Platform tools (`router.py`, `router_sql.py`) and tests updated to import from `_impl/`.

- [x] 517 tests passing, zero regressions
- [x] `ruff check` clean, `ruff format` clean

**Security DoD (Phase 5)**: All router tools have `required_scopes: ["router:execute"]`. Config schemas use `frozen=True` + `extra="forbid"`. No bare `except Exception` in adapters. Token attenuation preserved via `make_secure_node()`. M2.1–M2.5, M7.4, M10.3 enforced. See [Security Mitigation](./done/high_security_mitigation.md).

### Phase 5e: Platform Tools Restructuring

**Problem**: The current `platform_tools/` directory inherited the old monolithic graph layout. Files were moved without rethinking their purpose. Concrete violations:

1. **Locale-specific string in platform code**: `visualizer.py` line 381 hardcodes `"Висновок"` (Ukrainian for "Conclusion") as a string match for component ordering. Platform code must be language-agnostic — component ordering should be driven by `type` field or consumer-provided config, never by locale-specific content matching.
2. **Federated tool masquerading as platform tool**: `executor.py` receives `sql_tool: BaseTool` from the consumer (e.g., NSZU provides DB access). This is a federated tool handler — the consumer owns the database. It should not be inside `platform_tools/`.
3. **Graph state in platform tools**: `state.py` (`SqlAnalyticsState`) and `schemas.py` (`SqlAnalyticsStateUpdate`) define the graph's state shape. Graph state is a graph-level concern, not a tool concern.
4. **Duplicate functionality**: `trace.py` is an SQL-specific copy of the generic `reflect.py` platform tool. Only difference: hardcoded `agent_id: "sql_analytics"` and extra metadata fields. Should be unified.
5. **PII wrapper in wrong location**: `pii.py` wraps Zero service calls. PII is Zero's responsibility — it's already available as a service tool in manifests. No separate platform wrapper needed.
6. **`_impl/` naming**: vague Java-ism that communicates nothing about contents.

**Goal**: Each platform tool file is self-contained (config + registration + logic). Only genuinely domain-specific nodes get subdirectories. Generic capabilities are top-level and reusable by any project.

#### Target structure

```
platform_tools/
  __init__.py            # PlatformToolRegistry bootstrap

  # ── Universal tools (self-contained: config + registration + adapter + logic) ──
  extract.py             # router_extract_query — parse user input from messages
  intent.py              # router_detect_intent — intent classification/routing
  retrieve.py            # router_retrieve — document retrieval from Brain
  generate.py            # router_generate — LLM response with context
  ground.py              # router_ground — native search grounding
  reflect.py             # router_reflect — execution trace to Brain (absorbs sql/trace.py)
  suggest.py             # router_suggest — follow-up suggestions
  no_results.py          # router_no_results — empty-result handling
  visualize.py           # router_visualize — generic: data → LLM → UI components
  rlm.py                 # router_rlm_process — large-context processing
  content.py             # router_summarize, router_translate, etc.

  # ── SQL-specific (only what's genuinely SQL query planning/verification) ──
  sql/
    __init__.py          # SQL tool configs + registration
    planner.py           # router_sql_plan (schema + question → SQL via LLM)
    verifier.py          # router_sql_verify (result validation via LLM)
    helpers.py           # SQL parsing internals (extract_json, validate_sql_syntax)
```

#### What moves and why

| File | Current | Target | Reason |
|------|---------|--------|--------|
| RAG logic (`extract.py`, `intent.py`, etc.) | `_impl/rag/` | Top-level `platform_tools/` | Not RAG-specific — universal pipeline primitives. Each file becomes self-contained (merges config+adapter from old `router.py`). |
| `visualizer.py` | `_impl/sql/` | Top-level `visualize.py` | Data→LLM→components is generic. Remove `"Висновок"` hardcode — ordering by `type` field or consumer config. |
| `trace.py` | `_impl/sql/` | **Delete** — absorbed by `reflect.py` | Identical to generic reflect with hardcoded `agent_id`. Add configurable metadata fields to `reflect.py` instead. |
| `executor.py` | `_impl/sql/` | **Remove from platform_tools** — federated | Consumer provides DB. Registered as federated tool in SQL template YAML. |
| `pii.py` | `_impl/sql/` | **Remove from platform_tools** | Zero service tool — already in manifest. SQL nodes call Zero tools directly. |
| `state.py` + `schemas.py` | `_impl/sql/` | `cortex/states/sql.py` or alongside template | Graph state ≠ tool. |
| `planner.py`, `verifier.py`, `helpers.py` | `_impl/sql/` | `platform_tools/sql/` | Genuinely SQL-specific (schema-to-SQL, SQL verification). |
| `_impl/` directory | exists | **Delete** | Replaced by meaningful names (`sql/`). |

#### Checklist

- [x] **5e.1** Merge each RAG logic file with its corresponding config+adapter from `router.py` into self-contained top-level files: `extract.py`, `intent.py`, `retrieve.py`, `generate.py`, `ground.py`, `reflect.py`, `suggest.py`, `no_results.py`.
- [x] **5e.2** Extract visualizer into generic `visualize.py`. Remove `"Висновок"` hardcode — ordering driven by component `type` field or consumer-supplied `component_order` config.
- [x] **5e.3** Absorb `sql/trace.py` into `reflect.py` — add configurable `metadata_fields` to `ReflectConfig` for domain-specific trace data (SQL query text, format, etc.).
- [x] **5e.4** Remove `executor.py` from `platform_tools/` — becomes a federated tool handler in the SQL template YAML. Consumer registers `execute_sql` binding.
- [x] **5e.5** Remove `pii.py` from `platform_tools/` — SQL nodes import `PiiSession` from Zero service toolkit or use Zero tools directly via manifest.
- [x] **5e.6** Move `state.py` + `schemas.py` to `cortex/states/sql.py` (graph-level concern).
- [x] **5e.7** Create `platform_tools/sql/` with only: `planner.py`, `verifier.py`, `helpers.py`.
- [x] **5e.8** Delete `_impl/` directory entirely.
- [x] **5e.9** Delete old `router.py` (split into individual files) and `router_sql.py` (split into `sql/` + generic `reflect`/`visualize`).
- [x] **5e.10** Update all imports: platform tools, tests, YAML templates.
- [x] **5e.11** Full test suite passes. `ruff check` + `ruff format` clean.
- [x] **5e.12** Update `graphs/__init__.py` docstring with final directory tree.

**Security DoD (Phase 5e)**: No change to security surface — restructuring only. All tools retain `required_scopes: ["router:execute"]`, `frozen=True`, `extra="forbid"`. Zero platform boundary violations resolved (no domain words in platform code).

**Dependency**: Independent — can execute before or after Phase 8.

### Phase 5d: RLM Platform Tool + Commerce Matcher Migration

**Problem**: The RLM (Recursive Language Model) capability currently lives entirely inside `commerce/matcher/rlm_bulk/` — 10 files, ~53kB of code, tightly coupled to commerce BiDi calls (`export_unmatched_products`, `export_site_products`, `bulk_link_products`, `report_matcher_progress`). This makes RLM unusable for any other project or task (taxonomy classification, bulk dedup, large-scale analysis). The `RLMLLM` provider (`modules/models/llm/rlm.py`) is already universal, but the **graph-level integration** is commerce-only.

**Goal**: Extract RLM as a universal platform tool (`router_rlm_process`), create a reusable `rlm_bulk_matcher.yaml` template, and migrate the commerce matcher to use both — while preserving exact current behavior throughout.

#### Architecture: What moves where

```
BEFORE (all in commerce/matcher/rlm_bulk/):
  node.py          → brand-by-brand BiDi loop + RLMBulkMatcher calls
  matcher.py       → 3-stage pipeline (exact → normalized → RLM)
  bidi.py          → commerce-specific BiDi client
  stages.py        → deterministic matching (EAN, SKU, Gardener fields)
  prompts.py       → product matching prompts
  parser.py        → RLM response parsing → ProductMatch extraction
  fallback.py      → chunked fallback when RLM unavailable
  types.py         → ProductMatch, BulkMatchResult
  utils.py         → slim_products serialization

AFTER:
  Platform layer (router — zero commerce imports):
    platform_tools/router_rlm.py   → router_rlm_process tool
                                     (wraps model_registry.create_llm("rlm/..."))
                                     Config: rlm_environment, max_iterations, max_timeout,
                                     task_type, custom_tools_schema
    templates/rlm_bulk_matcher.yaml → template with federated + platform nodes

  Domain layer (commerce — stays in commerce/matcher/):
    rlm_bulk/bidi.py         → STAYS (commerce federated tool handlers)
    rlm_bulk/stages.py       → STAYS (commerce deterministic matching)
    rlm_bulk/prompts.py      → STAYS (commerce matching prompt assembly)
    rlm_bulk/parser.py       → STAYS (commerce RLM response → ProductMatch)
    rlm_bulk/matcher.py      → REFACTORED: delegates LLM call to router_rlm_process
    rlm_bulk/node.py         → REFACTORED: brand-by-brand loop uses federated tools
    rlm_bulk/types.py        → STAYS
    rlm_bulk/utils.py        → STAYS
    rlm_bulk/fallback.py     → STAYS
```

#### Migration strategy: 3 stages (backward-compatible at every step)

**Stage 1: Extract `router_rlm_process` platform tool (Router-side)**

The platform tool wraps `model_registry.create_llm("rlm/...")` with a standardized interface. It does NOT know about products, matching, or commerce — it's a generic "run RLM with these items and this prompt" capability.

```python
# platform_tools/router_rlm.py
class RLMProcessConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rlm_environment: str = "docker"    # local | docker | modal | prime
    max_iterations: int = Field(default=15, ge=1, le=50)
    max_timeout: float = Field(default=300.0, ge=10, le=3600)
    task_type: str = "matching"        # matching | classification | dedup | analysis
    verbose: bool = False

@registry.register("router_rlm_process", ...)
async def execute_rlm_process(state, config: RLMProcessConfig) -> dict:
    # 1. Read items from state (state["items_a"], state["items_b"])
    # 2. Read prompt from state (state["rlm_prompt"])
    # 3. Create RLM model via model_registry.create_llm("rlm/...", environment=...)
    # 4. Execute with custom_tools = items as Python variables
    # 5. Return raw RLM output in state["rlm_result"]
```

**Stage 2: Create `rlm_bulk_matcher.yaml` template (Router-side)**

The template orchestrates the flow: federated data fetching → deterministic pre-matching → RLM deep matching → federated result upload. The brand-by-brand iteration stays in the orchestrating node.

```yaml
name: rlm_bulk_matcher
version: "1.0"
description: >
  Brand-by-brand bulk product matcher using deterministic stages + RLM.

defaults:
  model: rlm/gpt-5-mini

nodes:
  - name: fetch_brands
    type: federated
    tool_binding: export_matcher_brands

  - name: iterate_brands
    type: federated
    tool_binding: run_brand_matching_loop
    # This is the orchestrator — runs per-brand:
    # 1. fetch supplier/site products (federated)
    # 2. run exact+normalized stages (local deterministic)
    # 3. call router_rlm_process (platform tool)
    # 4. upload results (federated)

  - name: aggregate_results
    type: federated
    tool_binding: report_final_stats

edges:
  - from: __start__
    to: fetch_brands
  - from: fetch_brands
    to: iterate_brands
  - from: iterate_brands
    to: aggregate_results
  - from: aggregate_results
    to: __end__
```

**Stage 3: Refactor `RLMBulkMatcher.match_all()` to delegate to `router_rlm_process` (Commerce-side)**

Currently `matcher.py` calls `model_registry.create_llm("rlm/...")` directly. After migration, it calls `router_rlm_process` via the platform tool registry, gaining:
- Token scope enforcement (`router:execute` verified)
- Immutable config validation (frozen Pydantic)
- Observability (trace injection, token tracking)
- Config hierarchy (per-node model override via manifest)

The BiDi brand loop (`node.py`) becomes a federated tool handler that the consumer project registers. The loop logic stays identical — only the entry point changes from direct graph execution to federated tool invocation.

#### Checklist

**Stage 1: Platform Tool (Router)** ✅
- [x] **5d.1** Created `platform_tools/router_rlm.py` with `RLMProcessConfig` (frozen, forbid, bounded fields: `max_output_tokens` 64–200k, `temperature` 0–2, `confidence_threshold` 0–1, `reasoning_effort` enum).
- [x] **5d.2** Registered `router_rlm_process` in `PlatformToolRegistry` with `required_scopes: ["router:execute"]`.
- [x] **5d.3** Executor: reads `state[custom_tools_key]` for items, `state["rlm_prompt"]` for prompt, delegates to `model_registry.create_llm("rlm/...")`. Writes `state[output_key]` with response + usage stats.
- [x] **5d.4** `router_` self-hosted prefix validated — skips service dependency check.
- [x] **5d.5** 31 tests (RED→GREEN): config validation (7), registration (4), config schema validation (3), scope enforcement (3), executor contract (7), template loading (7).
- [x] **5d.6** Missing model → `PlatformServiceError`; unexpected errors wrapped in `PlatformServiceError`.

**Stage 2: Template (Router)** ✅
- [x] **5d.7** Created `cortex/templates/rlm_bulk_matcher.yaml` — 3 nodes (fetch_brands, iterate_brands, aggregate_results).
- [x] **5d.8** Template compilation verified via test.
- [x] **5d.9** Added to `builtin_graphs` in `dispatcher.py` and `_yaml_template_aliases` in `registration.py`.
- [x] **5d.10** 7 template tests: loading, node count, node names, tool bindings, federated types, edges, config.

**Stage 3: Commerce Delegation (done together with extension migration)**
- [x] **5d.11** `RLMBulkMatcher.match_all()` already uses `RouterClient.execute_node(graph="rlm_bulk_matcher", node="rlm_process")`. Fixed security bugs: raw `tenant_id` string replaced with `mint_client_token()`, `tenant_id` removed from state payload (SPOT). *(2026-04-16)*
- [x] **5d.12** Created `node.py` — `rlm_bulk_match_node` is a re-export alias of `handlers.run_brand_matching_loop` (already `@federated_tool` registered). Fixes broken `__init__.py` import. *(2026-04-16)*
- [x] **5d.13** Commerce manifest has `rlm_bulk_matcher` graph entry (was already partially present). Completed: *(2026-04-16)*
  - Added `ManifestFederatedToolBinding` model to `core.manifest.models` (avoids cross-layer import)
  - Added `federated_tools: dict[str, ManifestFederatedToolBinding]` to `RouterGraph` (was `extra="forbid"`, missing field caused `ValidationError`)
  - Fixed duplicate `secrets` block in commerce manifest (merged into one canonical block)
  - Manifest now parses cleanly via `ContextUnityProject.model_validate()` with `federated_tools` and `router_callbacks` intact
  - 4 RED→GREEN tests in `TestRouterGraphFederatedTools`: field acceptance, handler preservation, default empty dict, router_callbacks round-trip

- [x] **5d.14** `create_rlm_bulk_matcher_subgraph()` created in `node.py` — dispatches to `rlm_bulk_matcher` graph via `RouterClient.execute_agent()` with minted token. No `tenant_id` in payload. *(2026-04-16)*
- [x] **5d.15** 7 TDD tests (RED→GREEN): execute_node delegation, minted token contract, SPOT payload check, node.py importable, ToolRegistry registration, backward-compat entrypoint importable, entrypoint dispatch. Fixed stale `export_unmatched_products` import in handlers.py. *(2026-04-16)*


**RLM for other use cases (unlocked by Stage 1)**
- [x] **5d.16** ~~Taxonomy classification template~~ — Moved to [Commerce: Manifest Integration Phase 5](../_extensions/commerce/high_manifest_integration.md). Commerce owns domain templates.
- [x] **5d.17** ~~Entity deduplication template~~ — Moved to [Commerce: Manifest Integration Phase 5](../_extensions/commerce/high_manifest_integration.md).

**Security DoD (Phase 5d)**:
- `router_rlm_process` requires `router:execute` scope
- Config schema: `frozen=True`, `extra="forbid"`, bounded `max_iterations` (1-50), bounded `max_timeout` (10-3600)
- RLM environment validated against whitelist (`local`, `docker`, `modal`, `prime`)
- No commerce imports in `platform_tools/router_rlm.py`
- Federated tools scoped per-graph (matcher BiDi tools not visible to gardener graph)

**Dependency**: Stage 1-2 (Router-side) can proceed immediately. Stage 3 requires Phase 8 (multi-graph manifest) for the full federated tool scoping. Can start Stage 3 with backward-compatible imperative wiring before Phase 8 lands.

### Phase 6: Unified `retrieval_augmented` Template
- [x] **6.1** Design `data_sources[]` schema — `DataSourceDefinition(type, binding, description, config)` with `type: Literal["vector", "sql", "federated"]`, bounded fields, `frozen=True`, `extra="forbid"`. 7 Pydantic validation tests.
- [x] **6.2** Implement `intent_analyzer` node — LLM receives user query + data source descriptions → outputs `selected_sources[]`.
- [x] **6.3** Implement fan-out compiler — generates LangGraph `Send()` calls for parallel source execution.
- [x] **6.4** Implement `synthesizer` node — LLM merges results from multiple data sources into unified response.
- [x] **6.5** Implement `pipeline` feature toggles — `PipelineToggles(memory, reflection, verification, visualization, suggestions)` as frozen Pydantic model in `TemplateConfig`. Projects toggle stages via manifest config. 5 model tests + 3 integration tests.
- [x] **6.6** Implement `formatter` node — `router_format_output` platform tool. Auto-detects format (table/markdown/json) from intermediate_results, formats tabular data as markdown tables, adds source citations. Registered in `PlatformToolRegistry`, wired in template between reflect → format_output → __end__.
- [x] **6.7** `retrieval_augmented.yaml` template complete — 12 nodes (8 RAG + 4 SQL), conditional intent routing, pipeline toggles. E2E compilation verified (7 tests). Replaces both `rag_retrieval.yaml` and `sql_analytics.yaml`.
- [x] **6.8** Deprecate `rag_retrieval` and `sql_analytics` templates — keep as aliases that expand to `retrieval_augmented` with appropriate defaults:
  - `rag_retrieval` → `data_sources: [brain_search]`, `visualization: disabled`
  - `sql_analytics` → `data_sources: [federated_sql]`, `visualization: auto`
- [x] **6.9** Migrate existing consumer projects to unified template.
- [x] **6.10** Validation: multi-source queries return synthesized results from parallel data sources.
- [x] **6.11** Tests for fan-out, synthesis, adaptive formatting, and source selection.

**Security DoD (Phase 6)**: M7.3 (max_concurrent_sends limit for fan-out). See [Security Mitigation](./done/high_security_mitigation.md).

### Phase 7: Documentation ✅
- [x] **7.1** `services/router/AGENTS.md` — add Graph Compiler section (mandatory knowledge), platform tool categories, template structure, dispatcher routing, SecureNode wrapping, updated golden paths (Adding a Graph Template, Adding a Platform Tool).
- [x] **7.2** `services/router/README.md` — add Graph Compiler section with template example, platform tools table, updated architecture tree showing `compiler/` and `templates/`.
- [x] **7.3** `docs/website/src/content/docs/router/graph-compiler.md` — **[NEW]** comprehensive page: built-in templates (retrieval_augmented, gardener, enricher, news_pipeline), platform tools reference (18 RAG + SQL + content + service tools), template authoring guide, conditional edges, consumer overrides, security model (SecureNode, config immutability, compilation safety), file layout.
- [x] **7.4** `docs/website/src/content/docs/router/cortex.md` — rewrite: graph lifecycle, node types, RAG/SQL/content tool tables, intent routing, domain templates, debugging.
- [x] **7.5** `docs/website/src/content/docs/router/index.mdx` — update cards (Graph Compiler, Platform Tools), architecture tree, add graph-compiler link.

### Phase 8: Multi-Graph Manifest ✅

**Problem**: The original `contextunity.project.yaml` schema supported ONE `router.graph` object + a flat `router.tools[]` bag. Commerce needs multiple entry points (gardener, enricher, matcher, writer, chat), each triggering a different graph with different federated tools. The flat tool bag gives no compile-time validation that a graph's required federated tools are actually registered.

**Solution**: Evolve `router.graph` from a single object to a **map of graph entries**. Each entry declares its own template, overrides, and federated tool bindings. The key name stays `graph` — the value type changes from object to dict.

#### Target manifest shape

```yaml
router:
  default_graph: retrieval_augmented
  graph:
    gardener:
      template: "yaml:gardener"
      overrides:
        defaults:
          model: "vertex/gemini-2.5-flash"
      federated_tools:
        export_products_for_normalization:
          handler: "commerce.gardener.export_products"
        run_deterministic_pass:
          handler: "commerce.gardener.deterministic_normalize"
        update_normalized_products:
          handler: "commerce.gardener.update_products"
    enricher:
      template: "yaml:enricher"
      federated_tools:
        export_product_for_enrichment:
          handler: "commerce.enricher.export_context"
    matcher:
      template: "yaml:rlm_bulk_matcher"
      overrides:
        defaults:
          model: "rlm/gpt-5-mini"
        nodes:
          iterate_brands:
            config:
              max_timeout: 300
      federated_tools:
        export_matcher_brands:
          handler: "commerce.matcher.export_matcher_brands"
        run_brand_matching_loop:
          handler: "commerce.matcher.brand_matching_loop"
        report_final_stats:
          handler: "commerce.matcher.report_stats"
    retrieval_augmented:
      template: "yaml:retrieval_augmented"
      federated_tools:
        search_catalog:
          handler: "commerce.search.catalog_search"
```

#### Key semantics

| Property | Meaning |
|:---------|:--------|
| `default_graph` | Graph used by `StreamDispatcher()` when caller doesn't specify |
| `graph.<name>.template` | YAML template to compile (from `cortex/templates/`) |
| `graph.<name>.overrides` | Per-graph config overrides (merged at compile time) |
| `graph.<name>.federated_tools` | Tools scoped to this graph ONLY — not shared across graphs |
| `federated_tools.<binding>.handler` | Consumer-side callable path for BiDi stream dispatch |

#### Registration flow

1. Consumer sends `RegisterManifest` with `bundle.graph` (dict of graph entries)
2. Router iterates `graph` entries:
   - Validate each entry through `GraphEntry` Pydantic schema (`extra='forbid'`)
   - Load template YAML (or compile custom manifest)
   - Extract required `type: federated` tool bindings from template nodes
   - Validate: every federated binding has a declared handler in manifest → **fail-fast on mismatch**
   - Merge consumer overrides with template defaults
   - Compile graph atomically (compile-first-then-swap)
   - Store compiled graph keyed by `project:{project_id}:{graph_name}`
3. Registration succeeds → all graphs validated and compiled
4. Consumer calls:
   - `ExecuteAgent(graph="project_id:gardener")` → Router looks up scoped graph
   - `StreamDispatcher()` → uses `default_graph` entry

#### Checklist

- [x] **8.1** `GraphEntry` Pydantic schema: `template: str`, `overrides: dict`, `federated_tools: dict[str, FederatedToolBinding]`. All with `extra="forbid"`.
- [x] **8.2** `FederatedToolBinding` schema: `handler: str`, validated non-empty.
- [x] **8.3** Update `RegisterManifest` handler: accept `graph` dict, iterate, validate through `GraphEntry`, compile each.
- [x] **8.4** Store compiled graphs keyed by `project:{project_id}:{graph_name}` — `ExecuteAgent` resolves via multi-graph map.
- [x] **8.5** `_deregister_project` handles multi-graph dict cleanup with type guard.
- [x] **8.6** `resolve_graph` in `helpers.py` handles `{project_id}:{graph_key}` scoped lookups and default fallback.
- [x] **8.7** Tests: multi-graph registration, Pydantic validation (extra fields rejected), resolution, deregistration.
- [x] **8.8** Compile-time validation: for each graph, extract `type: federated` nodes from template, verify every `tool_binding` has a matching key in `federated_tools`. `_validate_federated_bindings()` validates before compilation.
- [x] **8.9** Graph isolation: federated tool bindings scoped per-graph. Each graph compiles independently → isolation by construction. `_validate_federated_bindings()` enforces per-graph binding scope.
- [x] **8.10** Update `contextunity.project.yaml` v1alpha schema in unified_project_manifest plan.
- [x] **8.11** Update SDK `register_and_start()` to send `graph` dict format (implemented via ArtifactGenerator).
- [x] **8.12** Documentation: all three layers (AGENTS.md, README.md, docs/website).

### Phase 8b: Legacy Graph Deletion ✅

All imperative graph implementations deleted from Router. Domain graphs now compile exclusively via YAML templates or custom manifests.

- [x] `cortex/graphs/commerce/` — deleted (gardener, enricher, matcher, lexicon, writer, chat, queue)
- [x] `cortex/graphs/news_engine/` — deleted (harvest, showrunner, archivist)
- [x] `graphs/__init__.py` — stripped all commerce/news_engine lazy exports
- [x] `registration.py` — removed hardcoded `elif template == "gardener"` and `"news_engine"` branches
- [x] Stale comments referencing deleted modules cleaned

**Security DoD (Phase 8)**: All graph entries validated via frozen Pydantic schemas (`extra="forbid"`). Registration rejects unknown fields via `ConfigurationError`. All exceptions inherit from `ContextUnityError`. No bare `ValueError` in graph resolution paths.

**Dependency**: Phase 8 depends on Phase 5b (templates exist) and Phase 4 (template loader).

---

## 5.1 RAG Retrieval — Detailed Node Analysis

*(Inlined from former `mid_rag_manifest_migration.md`)*

RAG retrieval graph (`cortex/graphs/rag_retrieval/`) is currently 1,233 LOC of node business logic across 9 modules + ~500 LOC of imperative graph wiring across 4 modules.

**Critical finding**: Nodes are NOT simple "call LLM with prompt" — they contain substantial business logic (taxonomy enrichment, JSON parsing, citation formatting, multi-key state output, pipeline orchestration). The generic `make_llm_node()` executor cannot replicate this. Each node becomes a `router_*` platform tool that preserves its business logic.

### Current Node → Platform Tool Mapping

| Node | Platform Tool | LOC | What it actually does | Why NOT `type: llm` |
|:-----|:-------------|:----|:------------|:-------------------|
| extract | `router_extract_query` | 48 | Initializes 12 default state keys, extracts query from messages | No LLM call — pure state init |
| intent | `router_detect_intent` | 240 | Taxonomy context building (`_build_taxonomy_context`), JSON parsing (`strip_json_fence`), multi-key output (intent, retrieval_queries, language, concepts) | Custom prompt composition + JSON validation |
| retrieve | `router_retrieve` | 46 | Calls `RagPipeline().execute()` — vector search + reranking + citation building + graph facts | NOT `brain_search` — full pipeline |
| grounding | `router_ground` | 229 | Native grounding with Google Search, context assembly from retrieved docs | External API integration |
| generate | `router_generate` | 261 | Multi-source prompt assembly, citation formatting, model fallback chain | Custom prompt composition + citations |
| reflect | `router_reflect` | 159 | Self-evaluation with JSON schema, quality scoring, retry decision | JSON schema validation |
| suggest | `router_suggest` | 133 | Graph service config, search suggestion from retrieved context | Config-driven behavior |
| no_results | `router_no_results` | 94 | Empathetic response with taxonomy awareness | Custom prompt + taxonomy |
| routing | conditional edge | 57 | Routes based on `should_retrieve` | → `condition_key` in YAML |
| memory | `brain_memory_read/write` | 23 | Already a platform tool | Already handled |

**Architecture**: 8 `router_*` platform tools + 2 `brain_*` platform tools + conditional edges. Graph wiring (graph.py, routing.py, agents.py) replaced by YAML template. Node logic files preserved as platform tool implementations.

### Target: `rag_retrieval.yaml` Template (v2.0)

```yaml
# services/router/src/contextunity/router/cortex/templates/rag_retrieval.yaml
name: rag_retrieval
version: "2.0.0"
description: "RAG pipeline — Router capabilities composed as platform tools"

defaults:
  model: openai/gpt-4o
  model_secret_ref: CU_ROUTER_DEFAULT_KEY

nodes:
  - name: extract_query
    type: platform
    tool_binding: router_extract_query

  - name: detect_intent
    type: platform
    tool_binding: router_detect_intent
    config:
      temperature: 0.0

  - name: retrieve
    type: platform
    tool_binding: router_retrieve
    config:
      top_k: 10
      rerank: true

  - name: ground
    type: platform
    tool_binding: router_ground

  - name: generate
    type: platform
    tool_binding: router_generate
    config:
      temperature: 0.7
      max_tokens: 4000

  - name: reflect
    type: platform
    tool_binding: router_reflect

  - name: no_results
    type: platform
    tool_binding: router_no_results

  - name: suggest
    type: platform
    tool_binding: router_suggest

edges:
  - from: __start__
    to: extract_query
  - from: extract_query
    to: detect_intent
  - from: detect_intent
    condition_key: should_retrieve
    condition_map:
      "true": retrieve
      "false": generate
  - from: retrieve
    to: ground
    condition_key: has_results
    condition_value: "true"
  - from: retrieve
    to: no_results
    condition_key: has_results
    condition_value: "false"
  - from: ground
    to: generate
  - from: generate
    to: reflect
  - from: reflect
    to: retrieve
    condition_key: needs_retry
    condition_value: "true"
  - from: reflect
    to: suggest
    condition_key: needs_retry
    condition_value: "false"
  - from: no_results
    to: suggest
  - from: suggest
    to: __end__

config:
  max_retries: 2
  timeout: 120

pipeline:
  memory: true       # auto-injects _memory_load/_memory_save
  suggestions: true
```

### Consumer Project Customization Examples

**Minimal — just use the template:**
```yaml
router:
  graph:
    template: rag_retrieval
```

**Override model globally:**
```yaml
router:
  graph:
    template: rag_retrieval
    config:
      default_model: anthropic/claude-sonnet-4-20250514
```

**Override specific nodes:**
```yaml
router:
  graph:
    template: rag_retrieval
    overrides:
      generate:
        config:
          model: anthropic/claude-sonnet-4-20250514
          temperature: 0.9
          max_tokens: 8000
      retrieve:
        config:
          top_k: 20
          rerank: false
          collection: specialized_docs
```

### RAG → Unified Template Transition (Phase 6)

After Phase 6, `rag_retrieval` becomes a convenience alias:
```yaml
# rag_retrieval.yaml (final form)
extends: retrieval_augmented
data_sources:
  - name: knowledge_base
    type: platform
    tool_binding: brain_search
    config:
      top_k: 10
      similarity_threshold: 0.7
      rerank: true
pipeline:
  visualization: disabled
  suggestions: true
  memory: true
```

Projects using `template: rag_retrieval` automatically benefit from improvements to the unified `retrieval_augmented` template without manifest changes.

---

## 6. Impact on Extension Plans

This plan is the **single blocker** for all downstream migrations:

| Phase | What it unblocks |
|:------|:----------------|
| **Phase 1-3** | Extensions (commerce, news_engine) can define graphs as manifest `template: custom` |
| **Phase 4** | Template system (loader, override merge, prompt resolver) — base infrastructure for YAML graphs |
| **Phase 5** | Internal graphs (RAG, sql_analytics) become `router_*` platform tools + YAML templates. Node business logic preserved, graph wiring replaced |
| **Phase 5b** ✅ | 7 universal `router_*` content tools (classify, generate_content, review_content, filter_content, plan_content, match_semantic, rlm_process) + 3 domain YAML templates (gardener, enricher, news_pipeline). Tools have zero domain imports — pure LLM capabilities reusable by any project. `router_rlm_process` wraps any base LLM with RLM REPL for massive context (50k+ items). |
| **Phase 5c** | Domain internal refactoring: commerce/news_engine node implementations delegate LLM calls to universal platform tools. `elif template ==` branches removed from registration.py. Done together with extension migration. |
| **Phase 5d** | RLM platform tool (`router_rlm_process`) + `rlm_bulk_matcher.yaml` template. Extracts RLM from commerce into a universal capability. Commerce matcher delegates LLM calls to platform tool, keeps BiDi/staging/prompts/parsing as domain logic. Unlocks RLM for taxonomy classification, entity dedup, large-scale analysis. |
| **Phase 6** | Universal `retrieval_augmented` template replaces separate rag/sql templates; consumer projects combine data sources in one pipeline |
| **Phase 7** ✅ | Documentation: AGENTS.md + README.md + docs/website fully cover the compiler, templates, platform tools, and security model |
| **Phase 8** ✅ | Multi-graph manifest: `router.graph` (map) replaces `router.graph` (singular object). Per-graph template + overrides + scoped federated tools. Compile-time validation of tool availability. Enables commerce/news multi-entry-point architecture. |

**Unblocking order**: Phase 1-3 unblock extensions for `template: custom`. Phase 4 adds template system. Phase 5 registers domain nodes as `router_*` tools. Phase 5b provides universal content tools + domain templates. Phase 5c migrates extension internals. Phase 5d extracts RLM as universal tool + commerce matcher migration. Phase 6 is the architectural end-state. Phase 7 documents everything. Phase 8 enables multi-entry-point domain integrations. Phase 8b deletes legacy imperative graphs.

### Security Enforcement (mandatory, all phases)

The compiler enforces platform-native security at every step. This is not a separate phase — it is embedded in every phase above.

| Rule | Mechanism | Where enforced |
|:-----|:----------|:---------------|
| **Every node is security-wrapped** | `make_secure_node()` on ALL compiled nodes — no exceptions | `build_custom_graph()` (Phase 1) |
| **Token attenuation per node** | `TokenBuilder.attenuate(permissions=node.required_permissions, agent_id=node.name)` | Node executor (Phase 1) |
| **Federated nodes get attenuated tokens** | BiDi stream receives a token scoped to `tool_binding` only, with shortened TTL | `make_federated_node()` (Phase 1) |
| **Platform nodes get scoped tokens** | `attenuate(permissions=[\"brain:read\"])` for read-only tools, etc. | `make_platform_node()` (Phase 1) |
| **Tenant isolation at compile time** | `allowed_tenants` from parent token inherited, immutable — graph cannot access other tenants | Template expansion (Phase 4) |
| **Secret references resolved via Shield** | `model_secret_ref` → Shield gRPC `GetSecret()` — Router never stores secrets in memory | `model_registry.create_llm()` (Phase 1) |
| **Provenance chain** | Every token.provenance records `[*user, >dispatcher, >rag_intent, >brain_search]` — full audit trail | All node executors |
| **Config validation at registration** | Invalid tool config → registration rejected, graph not compiled | `PlatformToolRegistry` (Phase 2) |

## 7. User Review Required

> [!IMPORTANT]
> **This is a significant architectural change.** Every graph in Router will eventually be compiled by the same engine. Imperative Python graph code becomes YAML configuration. The complexity shifts from "code per graph" to "one compiler, many templates."

> [!IMPORTANT]
> **Unified template (Phase 6)** merges RAG and SQL Analytics into one `retrieval_augmented` template with pluggable data sources. Consumer projects declare which sources they need — agent decides which to query per request. This requires fan-out/fan-in support in the compiler.

> [!WARNING]
> **Fan-out complexity.** Parallel data source execution requires careful state management. Each source writes to `state["source_results"][source_name]`. Synthesizer must handle partial failures (one source times out, others succeed).

> [!WARNING]
> **State flexibility vs safety.** Moving from typed `CustomGraphState` to generic `dict[str, Any]` gives flexibility but loses compile-time safety. Mitigation: optional Pydantic runtime schema validation referenced in manifest.

> [!IMPORTANT]
> **Template override granularity.** The `overrides` mechanism allows per-node config changes. Adding/removing nodes and edges requires `template: custom` with full definition. The `pipeline` feature toggles (memory, reflection, etc.) control which nodes are included.
