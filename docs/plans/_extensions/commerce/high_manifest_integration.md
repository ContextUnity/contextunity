# Commerce Manifest Integration — Declarative Graph Migration

**Initiative**: extensions/commerce → manifest-driven integration
**Priority**: High
**Status**: 🟢 Phases 1–3 Complete (Phase 4 Worker deferred)

**Master Plan:** [Unified Graph Architecture](../../router/high_unified_graph_architecture.md) — Coordination roadmap

(See [Graph Compiler](../../router/done/high_graph_compiler.md) §2.2 for the Worker↔Router callback architecture.)

**Related Plans:**
- [Router: Unified Graph Compiler](../../router/done/high_graph_compiler.md) — Unified manifest-driven graph compiler with `router_*` platform tools (✅ all phases complete)
- [News Engine: Manifest Integration](../news/done/high_manifest_integration.md) — Analogous migration for news_engine (✅ Option B — extension removed)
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

### Matcher (`fetch_brands → iterate_brands → aggregate_results`)

The matcher is the most complex graph — it uses **RLM** (Recursive Language Models) for deep product matching against 50k+ item catalogues. RLM wraps a base LLM with a Python REPL, storing products as variables instead of prompt text.

| Node | What it does | Router imports | Manifest equivalent |
|:-----|:------------|:--------------|:-------------------|
| fetch_brands | BiDi: export matchable brands | `stream_executors` | `type: federated`, `tool_binding: export_matcher_brands` |
| iterate_brands | Per-brand: fetch products + exact/normalized stages + RLM | `model_registry`, `stream_executors`, `RLMBulkMatcher` | `type: federated`, `tool_binding: run_brand_matching_loop` (orchestrator) |
| aggregate_results | BiDi: report stats | `stream_executors` | `type: federated`, `tool_binding: report_final_stats` |

**RLM Migration (Phase 5d):**
- `router_rlm_process` platform tool (Router-side) wraps `model_registry.create_llm("rlm/...")` — task-agnostic, zero commerce imports
- `rlm_bulk_matcher.yaml` template (Router-side) orchestrates the federated + platform node flow
- Commerce keeps domain logic: BiDi client, deterministic stages (EAN/SKU/Gardener matching), matching prompts, response parsing
- The brand-by-brand loop becomes a federated tool handler (`run_brand_matching_loop`)
- See [Graph Compiler Phase 5d](../../router/done/high_graph_compiler.md) for the detailed 3-stage migration plan

## 4. Dependency: Router Platform Tools (Phase 5) + Multi-Graph (Phase 8)

All Router-side dependencies are complete:
1. [Router: Unified Graph Compiler Phase 5b](../../router/done/high_graph_compiler.md) — `router_*` platform tools + YAML templates (gardener, enricher) ✅
2. [Router: Unified Graph Compiler Phase 5d](../../router/done/high_graph_compiler.md) — `router_rlm_process` platform tool + `rlm_bulk_matcher.yaml` template ✅
3. [Router: Unified Graph Compiler Phase 8](../../router/done/high_graph_compiler.md) — Multi-graph manifest (`router.graph` map, v1alpha6) ✅

Required Router-side capabilities — all delivered:
- Real LLM call via `model_registry.create_llm()` ✔️
- `prompt_ref` resolution ✔️
- `response_format` support (structured JSON output) ✔️
- Federated tool execution via `make_federated_node()` (BiDi stream) ✔️
- `router_*` platform tool adapter (Phase 5) ✔️
- Built-in templates: `gardener.yaml`, `enricher.yaml`, `rlm_bulk_matcher.yaml` ✔️
- Multi-graph manifest with per-graph federated tool scoping (Phase 8) ✔️

### Phase 1: Multi-Graph Manifest Migration ✅
- [x] **1.1** Update consumer project `contextunity.project.yaml` to use `router.graph` as a map of graph entries (multi-graph format).
- [x] **1.2** Gardener graph: `template: "yaml:gardener"` with overrides + scoped federated tools.
- [x] **1.3** Enricher graph: `template: "yaml:enricher"` with overrides + scoped federated tools.
- [x] **1.4** Writer graph: `template: "yaml:enricher"` with `task: description_generation` config + enricher's federated tools.
- [x] **1.5** Matcher graph: `template: "yaml:rlm_bulk_matcher"` with scoped federated tools (see Phase 5d in Graph Compiler).
- [x] **1.6** RAG chat graph: `template: "yaml:retrieval_augmented"` with catalog search federated tool.
- [x] **1.7** Validation: all 5 graphs compile — `test_manifest_all_graphs_resolve_to_templates()` confirms each template resolves via `load_template()`.

### Phase 2: Commerce Federated Tool Handlers
- [x] **2.1** Extract BiDi clients into federated tool handler functions (`run_deterministic_pass`, `export_product_for_enrichment`, `update_enriched_product`, `export_products_for_normalization`, `update_normalized_products`).
- [x] **2.2** Register handlers via `@federated_tool` decorator in `mcp/tools/gardener.py` + `mcp/tools/enrichment.py`.
- [x] **2.3** Deterministic pass logic (`run_deterministic_pass`) extracted as federated handler calling `pim.normalization`.
- [x] **2.4** RLM matcher: `run_brand_matching_loop` handler registered, calls `router_rlm_process` for LLM execution.
- [ ] **2.5** Validation for each graph: federated tools execute correctly via BiDi.

### Phase 3: Cleanup commerce package
- [x] **3.1** Remove `router_graph/` from commerce (graphs are now YAML templates in Router)
- [x] **3.2** Remove `contextunity-router`, `langgraph`, `langchain` from `pyproject.toml` dependencies
- [x] **3.3** Domain helpers (`run_deterministic_pass`) remain in `mcp/tools/gardener.py` as federated handlers.
- [x] **3.4** Validated: `contextunity-router`, `langgraph`, `langchain` absent from `pyproject.toml` dependencies.

### Phase 4: Worker integration
- [ ] **4.1** Manifest registers workflows in Worker instead of local Huey
- [ ] **4.2** Commerce Worker workflows (gardener schedule, enrichment schedule) — via manifest `worker:` section
- [ ] **4.3** Remove `contextunity-worker` from commerce hard dependencies (becomes manifest-driven).

### Phase 5: RLM bulk templates (future)
*Moved from [Graph Compiler 5d.16–5d.17](../../router/high_graph_compiler.md)*
- [ ] **5.1** Taxonomy classification template: `bulk_classifier.yaml` using `router_rlm_process` + `RLMContextHandler.prepare_taxonomy_classification_prompt()`. Bulk-classify products into taxonomy via RLM REPL session (50k+ items).
- [ ] **5.2** Entity deduplication template: `entity_dedup.yaml` using `router_rlm_process` with custom dedup prompts. Find near-duplicate brands/products/technologies across large catalogs.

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

### 6.2 Full Manifest Example (Multi-Graph)

```yaml
apiVersion: "contextunity/v1alpha6"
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
  default_graph: "retrieval_augmented"

  graph:
    # ── Product Normalization ──
    gardener:
      template: "yaml:gardener"
      overrides:
        defaults:
          model: vertex/gemini-2.5-flash
      federated_tools:
        export_products_for_normalization:
          handler: "commerce.gardener.export_products"
        run_deterministic_pass:
          handler: "commerce.gardener.deterministic_normalize"
        update_normalized_products:
          handler: "commerce.gardener.update_products"

    # ── Product Enrichment ──
    enricher:
      template: "yaml:enricher"
      overrides:
        defaults:
          model: openai/gpt-4o
        nodes:
          review:
            model: anthropic/claude-sonnet-4
      federated_tools:
        export_product_for_enrichment:
          handler: "commerce.enricher.export_context"
        update_enriched_product:
          handler: "commerce.enricher.update_product"

    # ── RLM Bulk Matcher ──
    rlm_bulk_matcher:
      template: "yaml:rlm_bulk_matcher"
      overrides:
        defaults:
          model: rlm/gpt-5-mini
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

    # ── RAG Chat ──
    retrieval_augmented:
      template: "yaml:retrieval_augmented"
      federated_tools:
        search_catalog:
          handler: "commerce.search.catalog_search"

  worker:
    mode: "durable-orchestrator"
    workflows:
      - workflow_type: "gardener_batch"
        task_queue: "commerce-gardener"
        trigger: "manual"
        router_callbacks:
          - node_type: "llm"
            model: "openai/gpt-5-mini"
            model_secret_ref: "CU_ROUTER_GARDENER_KEY"
            prompt_ref: "gardener_classify"
            response_format: "json"
            max_calls: 5000
            required_scope: "router:execute_node"

    schedules:
      - id: "gardener-batch-poll"
        workflow_type: "gardener_batch_poll"
        cron: "*/15 * * * *"
        timezone: "Europe/Kyiv"

    execution_policy:
      retries: 3
      timeouts:
        run: 3600
        task: 300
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

> [!NOTE]
> **All Router dependencies resolved.** Graph Compiler Phases 5b, 5d, and 8 are complete. All templates (`gardener.yaml`, `enricher.yaml`, `rlm_bulk_matcher.yaml`) and multi-graph manifest (v1alpha6) are production-ready. See [Graph Compiler](../../router/done/high_graph_compiler.md).

> [!IMPORTANT]
> **Multi-Graph Manifest**: Commerce uses `router.graph` (map) instead of the old singular `router.graph`. Each graph (gardener, enricher, matcher, chat) has its own template, model overrides, and scoped federated tools.

> [!IMPORTANT]
> **RLM Matcher**: The matcher uses `router_rlm_process` platform tool via `rlm_bulk_matcher.yaml` template. Commerce keeps all domain logic (BiDi, staging, prompts, parsing). Only the LLM execution moves to the platform layer.

> [!IMPORTANT]
> **Batch API → Worker**. Instead of inline batch mode in graph nodes, batch operations become Worker workflows per the `durable-orchestrator` pattern.

> [!WARNING]
> **Gardener deterministic pass**. Currently `run_deterministic_pass()` executes as part of a graph node. In the manifest model, this becomes a federated tool — Commerce executes deterministic pass locally, returns results via BiDi, Router then supplements with LLM.
