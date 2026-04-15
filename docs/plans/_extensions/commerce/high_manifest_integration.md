# Commerce Manifest Integration — Declarative Graph Migration

**Initiative**: extensions/commerce → manifest-driven integration
**Priority**: High
**Status**: 📋 Planning

**Master Plan:** [Unified Graph Architecture](../../router/high_unified_graph_architecture.md) — Coordination roadmap

**Related Plans:**
- [Router: Declarative YAML Plugin Architecture](../../router/high_router_plugin_system.md) — Plugin manifest system that provides graph capabilities
- [Router: Unified Graph Compiler](../../router/high_graph_compiler.md) — Unified manifest-driven graph compiler with `router_*` platform tools
- [News Engine: Manifest Integration](../news_engine/high_manifest_integration.md) — Analogous migration for news_engine
- [Unified Project Manifest](../../_platform/done/unified_project_manifest.md) — Canonical project connection contract
- [Manifest-Driven Federated Execution](../../_platform/done/high_manifest_federated_execution.md) — BiDi execution model

## 1. Context & Goal

Commerce extension currently contains `router_graph/` — imperative LangGraph Python code (gardener, enricher, writer, matcher) with **40+ direct imports from `contextunity.router.*`**. This makes `contextunity-ext-commerce` dependent on the full Router service package (~40MB with LangGraph/LangChain).

**Goal**: Migrate commerce to manifest-driven integration with Router via `contextunity.project.yaml`. Commerce must have zero dependency on `contextunity-router` as a pip package.

**Rationale**:
- Consumer projects install `contextunity-ext-commerce` — they only need Django PIM, not the entire Router
- Router already has `compiler/builder.py` (manifest graph compiler) that compiles graphs from YAML nodes/edges/config
- Manifest `contextunity.project.yaml` is the canonical project connection contract (per `unified_project_manifest` plan)
- BiDi federated execution is already implemented (tools execute on the project side via gRPC stream)

**End state**: Commerce is a Django package with zero Router dependencies. It integrates into the ecosystem through the manifest.

## 2. Boundaries & Invariants

### Files affected
- `extensions/commerce/pyproject.toml` — remove `contextunity-router`, `langgraph`, `langchain`
- `extensions/commerce/src/contextunity/commerce/router_graph/` — refactor or remove
- Consumer project `contextunity.project.yaml` — switch to `template: custom`
- `services/router/src/contextunity/router/cortex/graphs/compiler/builder.py` — production-ready enhancements (see [Router: Unified Graph Compiler](../../router/high_graph_compiler.md))

### Must NOT break
- `compiler/builder.py` — changes are additive only
- BiDi tool execution — already works, preserve the contract
- Django PIM — admin, harvester, MCP tools remain unchanged
- Router core — zero domain-specific imports

### Key invariant
Commerce `router_graph/` currently contains 3 types of code:
1. **Domain logic** (normalizer, deterministic pass, prompt preparation) — STAYS in commerce as federated tool handlers
2. **Router internals** (model_registry, config_resolution, stream_executors) — MOVES to manifest + Router generic nodes
3. **BiDi clients** (GardenerBiDi, EnricherBiDi) — already abstracted, but import `stream_executors` directly. Will transition to SDK-based execution.

## 3. Current Graph Analysis

### Gardener (`fetch_and_prepare → normalize → write_results`)
| Node | What it does | Router imports | Manifest equivalent |
|:-----|:------------|:--------------|:-------------------|
| `fetch_and_prepare` | BiDi: export taxonomy + products | `stream_executors` | `type: federated`, `tool_binding: export_products` |
| `normalize` | Deterministic pass + LLM call | `model_registry`, `config_resolution`, `OpenAIBatchClient` | `type: platform`, `tool_binding: router_classify_product` (LLM) + `type: federated`, `tool_binding: run_deterministic_pass` (domain logic) |
| `write_results` | BiDi: update_normalized_products | `stream_executors` | `type: federated`, `tool_binding: update_normalized` |

**Challenge**: The `normalize` node is complex. It contains:
- Deterministic pass (color/size resolution) — domain logic → federated tool
- LLM pass (classification) — Router capability → `router_classify_product` platform tool
- Batch API flow (submit/status/import) — see §6 (Worker)

### Enricher (`prepare → enrich → review`)
| Node | Router imports | Manifest mapping |
|:-----|:--------------|:----------------|
| prepare | `stream_executors` | `type: federated` |
| enrich | `model_registry`, `config_resolution`, `language_tool` | `type: platform`, `tool_binding: router_enrich_product` |
| review | `model_registry` | `type: platform`, `tool_binding: router_enrich_product` (review pass) |

### Writer (`generate_uk → generate_en → postprocess`)
| Node | Router imports | Manifest mapping |
|:-----|:--------------|:----------------|
| generate | `model_registry`, `config_resolution` | `type: platform`, `tool_binding: router_generate_description` |
| postprocess | `language_tool` | `type: platform`, `tool_binding: language_tool` (already registered) |

### Matcher (`fetch → compute_trigrams → llm_rerank → write`)
| Node | Router imports | Manifest mapping |
|:-----|:--------------|:----------------|
| fetch | `stream_executors`, `brain_token` | `type: federated` |
| compute_trigrams | none (pure domain logic) | `type: federated` (runs in consumer process) |
| llm_rerank | `model_registry`, `shield_client` | `type: platform`, `tool_binding: router_match_products` |
| write | `stream_executors` | `type: federated` |

## 4. Dependency: Router Platform Tools (Phase 5)

This plan depends on [Router: Unified Graph Compiler Phase 5](../../router/high_graph_compiler.md) — `router_*` platform tools infrastructure.

`make_llm_node()` is production-ready (Phase 1 complete). Commerce nodes need `router_*` platform tool registration (same adapter pattern as RAG/SQL).

Required Router-side capabilities (all implemented in Phase 1–4):
- Real LLM call via `model_registry.create_llm()` ✔️
- `prompt_ref` resolution ✔️
- `response_format` support (structured JSON output) ✔️
- Federated tool execution via `make_federated_node()` (BiDi stream) ✔️
- `router_*` platform tool adapter (Phase 5) ⭕ pending

## 5. Execution Steps (Embedded ToDo)

### Phase 1: Manifest for Gardener (pilot)
*Blocked by: [Unified Graph Compiler Phase 5](../../router/high_graph_compiler.md)*
- [ ] **1.1** Switch consumer project `contextunity.project.yaml` to `template: custom` with nodes/edges for gardener pipeline.
- [ ] **1.2** Prompts (system prompt for normalization) — transmitted as `prompt_ref` or via manifest `config`.
- [ ] **1.3** Federated tools (already exist as MCP tools):
  - `export_taxonomy`
  - `export_products_for_normalization`
  - `update_normalized_products`
  - `run_deterministic_pass` (new — domain logic runs locally in consumer process)
- [ ] **1.4** Validation: gardener works via manifest identically to old imperative code.

### Phase 2: Manifest for Enricher, Writer, Matcher
- [ ] **2.1** Enricher → nodes/edges/tools in manifest
- [ ] **2.2** Writer → nodes/edges/tools in manifest
- [ ] **2.3** Matcher → nodes/edges/tools in manifest
- [ ] **2.4** Validation for each.

### Phase 3: Cleanup commerce package
- [ ] **3.1** Move domain-specific helpers (normalizer, deterministic_pass, prompt_preparation) to `commerce/ai/` (remain as federated tools / MCP tools)
- [ ] **3.2** Remove `router_graph/` from commerce (or convert to federated tool handlers only)
- [ ] **3.3** Remove `contextunity-router`, `langgraph`, `langchain` from `pyproject.toml` dependencies
- [ ] **3.4** Final validation: `pip install contextunity-ext-commerce` without Router.

### Phase 4: Worker integration
- [ ] **4.1** Manifest registers workflows in Worker instead of local Huey
- [ ] **4.2** Commerce Worker workflows (gardener schedule, enrichment schedule) — via manifest `worker:` section
- [ ] **4.3** Remove `contextunity-worker` from commerce hard dependencies (becomes manifest-driven).

## 6. Worker Integration — Durable LLM Workflows & Sandbox

Commerce uses Worker for two distinct purposes:
1. **Durable workflows** (`worker_start_workflow`) — batch normalization, scheduled enrichment. These workflows call back Router for LLM execution (see [Graph Compiler §2.2](../../router/high_graph_compiler.md)).
2. **Sandbox code execution** (`worker_execute_code`) — data transforms that need isolation.

### 6.1 Batch Normalization Flow

Batch API (OpenAI Batch) is currently inline in gardener's `normalize` node. In the manifest model, it becomes a durable Worker workflow:

```
Consumer requests: "normalize 500 products"
     │
     ▼
Router graph:
     [fetch_products: federated] → export500 products via BiDi
     │
     [batch_normalize: platform / worker_start_workflow]
     │   workflow_type: gardener_batch
     │
  ┌──┴──────────────────────────────────────────────┐
  │  Temporal Workflow: gardener_batch (Worker)       │
  │                                                   │
  │  1. submit OpenAI batch job                       │
  │     (Worker has batch API key via its own config)  │
  │  2. poll until completed (activity with retry)    │
  │  3. for each result:                              │
  │     ┌──────────────────────────────────────────┐  │
  │     │ gRPC: Router.ExecuteNode(                │  │
  │     │   type: llm,                             │  │  ← Router callback
  │     │   model: openai/gpt-5-mini,              │  │     for classification
  │     │   prompt_ref: gardener_classify,          │  │     and verification
  │     │   state: {product, batch_result}          │  │
  │     │ ) → classification                       │  │
  │     └──────────────────────────────────────────┘  │
  │     checkpoint(product.id, classification)         │
  │                                                   │
  │  return {items: [...classified products]}         │
  └──┬──────────────────────────────────────────────┘
     │
     [write_results: federated] → update via BiDi
```

### 6.2 Full Manifest Example

```yaml
apiVersion: "contextunity/v1alpha1"
kind: "ContextUnityProject"
project:
  id: "my_commerce"
  tenant: "my_tenant"

services:
  router: { enabled: true }
  brain: { enabled: true }
  shield: { enabled: true }
  zero: { enabled: true }
  worker: { enabled: true }

router:
  graph:
    id: "gardener"
    template: "custom"
    nodes:
      # ── Sync graph: fetch → deterministic → classify → write ──
      - name: "fetch_products"
        type: "federated"
        tool_binding: "export_products_for_normalization"
        config:
          state_output_key: "products"

      - name: "deterministic_pass"
        type: "federated"
        tool_binding: "run_deterministic_pass"
        config:
          state_input_key: "products"
          state_output_key: "deterministic_results"

      - name: "classify"
        type: "llm"
        model: "openai/gpt-5-mini"
        model_secret_ref: "CU_ROUTER_GARDENER_KEY"
        prompt_ref: "gardener_classify"
        response_format: "json"
        pii_masking: false
        config:
          state_input_key: "deterministic_results"
          state_output_key: "classified_products"

      - name: "write_results"
        type: "federated"
        tool_binding: "update_normalized_products"
        config:
          state_input_key: "classified_products"

    edges:
      - from: "__start__"
        to: "fetch_products"
      - from: "fetch_products"
        to: "deterministic_pass"
      - from: "deterministic_pass"
        to: "classify"
      - from: "classify"
        to: "write_results"
      - from: "write_results"
        to: "__end__"

  tools:
    - name: "export_products_for_normalization"
      type: "export"
      execution: "federated"
    - name: "run_deterministic_pass"
      type: "transform"
      execution: "federated"
    - name: "update_normalized_products"
      type: "import"
      execution: "federated"

  worker:
    mode: "durable-orchestrator"
    workflows:
      # Batch normalization (large sets — submit OpenAI batch → poll → classify via Router callback)
      - workflow_type: "gardener_batch"
        task_queue: "commerce-gardener"
        trigger: "manual"

        # Worker callback config: which Router nodes can this workflow invoke?
        router_callbacks:
          - node_type: "llm"
            model: "openai/gpt-5-mini"
            model_secret_ref: "CU_ROUTER_GARDENER_KEY"
            prompt_ref: "gardener_classify"
            response_format: "json"
            max_calls: 5000          # budget limit per workflow run
            required_scope: "router:execute_node"

      # Periodic batch status polling
      - workflow_type: "gardener_batch_poll"
        task_queue: "commerce-gardener"
        trigger: "schedule"

    schedules:
      - id: "gardener-batch-poll"
        workflow_type: "gardener_batch_poll"
        cron: "*/15 * * * *"
        timezone: "Europe/Kyiv"

    execution_policy:
      retries: 3
      timeouts:
        run: 3600     # 1 hour max workflow
        task: 300      # 5 min per activity
```

### 6.3 Three Execution Modes for Commerce

| Mode | When | Manifest mapping | LLM calls |
|:-----|:-----|:----------------|:----------|
| **Sync graph** | ≤50 products, real-time | `type: llm` in graph nodes | Router direct |
| **Batch workflow** | >50 products, background | `worker_start_workflow` → Temporal | Worker → Router callback |
| **Code sandbox** | Custom data transforms | `worker_execute_code` | None (pure compute) |

The choice between sync and batch is made by the consumer project **before** invoking the graph. Small sets go through the sync graph directly; large sets are routed to the Worker workflow. The Router's role is identical in both cases — it provides LLM execution, whether called directly (sync) or via callback (batch).

## 7. Alignment with Canonical Contract

| Canonical concept | Implementation |
|:---|:---|
| `archetype: commerce-overlay` | ✅ Consumer project connects via manifest with commerce + router sections |
| `router.graph.mode: template` | ✅ Using `template: custom` with declarative nodes/edges |
| `router.tools[*].execution: federated` | ✅ Commerce tools (taxonomy, products) execute via BiDi |
| `worker.mode: durable-orchestrator` | ✅ Batch API becomes Worker workflow |
| `commerce.overlay_mode` | ✅ Commerce describes overlays, not Python imports |
| SDK `register_and_start()` + `tool_handler` | ✅ Consumer project registers and provides tool_handler callback |
| Zero-Knowledge Execution | ✅ Router never holds consumer DSN/secrets |

## 8. User Review Required

> [!IMPORTANT]
> **Dependency**: This plan is blocked by [Unified Graph Compiler Phase 5](../../router/high_graph_compiler.md). Commerce node implementations become `router_*` platform tools (same adapter pattern as RAG/SQL).

> [!IMPORTANT]
> **Batch API → Worker**. Instead of inline batch mode in graph nodes, batch operations become Worker workflows per the `durable-orchestrator` pattern.

> [!WARNING]
> **Gardener deterministic pass**. Currently `run_deterministic_pass()` executes as part of a graph node. In the manifest model, this becomes a federated tool — Commerce executes deterministic pass locally, returns results via BiDi, Router then supplements with LLM.
