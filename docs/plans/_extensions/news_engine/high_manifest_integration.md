# News Engine Manifest Integration — Declarative Graph Migration

**Initiative**: extensions/news_engine → manifest-driven integration
**Priority**: High
**Status**: 📋 Planning

**Master Plan:** [Unified Graph Architecture](../../router/high_unified_graph_architecture.md) — Coordination roadmap

**Related Plans:**
- [Commerce: Manifest Integration](../commerce/high_manifest_integration.md) — Analogous migration for commerce (same architectural pattern)
- [Router: Declarative YAML Plugin Architecture](../../router/high_router_plugin_system.md) — Plugin manifest system that provides graph capabilities
- [Router: Unified Graph Compiler](../../router/high_graph_compiler.md) — Unified manifest-driven graph compiler with internal_tool support
- [Unified Project Manifest](../../_platform/done/unified_project_manifest.md) — Canonical project connection contract

## 1. Context & Goal

News Engine extension (`extensions/news_engine`) is a **pure Router graph** — it contains zero Django models, zero project-side code. The entire package is `router_graph/` with LangGraph nodes (harvest, showrunner, archivist) that import `contextunity.router.*` internals.

Unlike commerce (which has both PIM and graphs), news_engine is **100% graph code**. This makes it a fundamentally different case:
- Commerce: needs package separation (PIM stays, graphs migrate to manifest)
- News Engine: the entire extension becomes unnecessary once consumer projects are manifest-driven

**Goal**: Consumer projects using news_engine graphs should connect via `contextunity.project.yaml` with `template: custom`. The news_engine extension either becomes a manifest plugin within the Router itself (per [YAML Plugin Architecture](../../router/high_router_plugin_system.md)) or is eliminated entirely once the custom builder is production-ready.

**Rationale**:
- News_engine has zero domain infrastructure — no Django models, no DB, no harvester
- Consumer projects already use `template: custom` with declarative nodes/edges
- `compiler/builder.py` already compiles graphs from YAML — this is the news_engine use case exactly
- News_engine dependency on `contextunity-router` creates circular coupling: Router extension depends on Router

**End state**: News_engine extension is either:
- **Option A**: Absorbed into Router as an internal manifest plugin (per [YAML Plugin Architecture Phase 3](../../router/high_router_plugin_system.md))
- **Option B**: Eliminated entirely — consumer projects describe their news pipeline declaratively through `contextunity.project.yaml`

## 2. Boundaries & Invariants

### Current structure
```
extensions/news_engine/
  pyproject.toml              ← depends on contextunity-router
  src/contextunity/news_engine/
    router_graph/
      agents/                 ← language_tool (re-exported from shared module)
      harvest/                ← LLM nodes for content harvesting
      showrunner/             ← LLM nodes for content generation
      archivist/              ← LLM nodes for archival/storage
      graph.py                ← build_news_engine_graph()
      state.py                ← NewsEngineState TypedDict
```

### Key observation
Every node in news_engine follows the same pattern:
1. Load prompt from config
2. Call LLM via `model_registry`
3. Return structured result
4. Optionally call a federated tool (BiDi)

This is **exactly** what `compiler/builder.py`'s `make_llm_node()` and `make_federated_node()` are designed to handle. The news_engine graph is the canonical use case for the custom builder.

### Must NOT break
- Consumer projects using `template: news_engine` graph — migration must be backward-compatible
- `language_tool` shared module — already migrated to `contextunity.router.modules.text`
- BiDi tool execution — `store_news_results` federated tool contract

## 3. Option Analysis

### Option A: Router Internal Plugin

Convert news_engine to a Router plugin (per [YAML Plugin Architecture Phase 3](../../router/high_router_plugin_system.md)):

```
services/router/plugins/news_engine/
  plugin.yaml
  plugin.py                    ← on_load(ctx): ctx.register_graph("news_engine", build_fn)
  graph.py                     ← build_news_engine_graph()
  nodes/                       ← harvest, showrunner, archivist nodes
```

**Pros**: Graph stays as imperative Python code with full Router access. Simple migration.
**Cons**: Router process still carries domain-specific code. Violates the principle of Router as generic cognition orchestrator.

### Option B: Full Manifest Migration (Recommended)

Consumer projects describe the news pipeline entirely through `contextunity.project.yaml`:

```yaml
router:
  graph:
    template: custom
    nodes:
      - name: harvester
        type: llm
        model: openai/gpt-5-mini
        model_secret_ref: CU_ROUTER_HARVESTER_KEY
        prompt_ref: harvest_prompt
        response_format: json
      - name: reporter
        type: llm
        model: openai/gpt-5-mini
        model_secret_ref: CU_ROUTER_REPORTER_KEY
        prompt_ref: reporter_prompt
      - name: store_results
        type: federated
        tool_binding: store_news_results
    edges:
      - from: __start__
        to: harvester
      - from: harvester
        to: reporter
      - from: reporter
        to: store_results
      - from: store_results
        to: __end__
  tools:
    - name: store_news_results
      execution: federated
```

**Pros**: Zero domain code in Router. Consumer projects own their pipeline configuration. Most flexible.
**Cons**: Requires production-ready custom builder. Complex graph logic (conditional edges, retries) must be expressible in YAML.

## 4. Dependency: Production-Ready Custom Builder

Both options depend on [Router: Unified Graph Compiler](../../router/high_graph_compiler.md):
- `make_llm_node()` must execute real LLM calls
- `make_federated_node()` must execute real BiDi federated tools
- `response_format` support for structured JSON output
- `prompt_ref` resolution from manifest config

Option B additionally requires the custom builder to handle the full graph complexity that news_engine currently has (conditional edges, multi-category iteration, etc.).

## 5. Execution Steps (Embedded ToDo)

### Phase 1: Validate custom builder covers news_engine patterns
*Blocked by: [Unified Graph Compiler](../../router/high_graph_compiler.md)*
- [ ] **1.1** Audit all news_engine nodes — confirm each maps to `make_llm_node()` or `make_federated_node()`.
- [ ] **1.2** Identify any news_engine-specific patterns that cannot be expressed via manifest YAML (e.g., iteration over categories, retry logic).
- [ ] **1.3** If gaps found → extend custom builder or fall back to Option A (Router plugin).

### Phase 2: Migrate consumer project manifest
- [ ] **2.1** Switch consumer project `contextunity.project.yaml` from `template: news_engine` to `template: custom` with equivalent nodes/edges.
- [ ] **2.2** Prompts — transmit via manifest `config` or `prompt_ref`.
- [ ] **2.3** `store_news_results` federated tool — already registered via BiDi, no changes needed.
- [ ] **2.4** Validation: pipeline produces identical output.

### Phase 3: Cleanup
- [ ] **3.1** Decision: Option A (keep as Router plugin) or Option B (remove entirely).
- [ ] **3.2** If Option B: remove `extensions/news_engine/` from monorepo.
- [ ] **3.3** If Option A: move to `services/router/plugins/news_engine/` per [YAML Plugin Architecture](../../router/high_router_plugin_system.md).
- [ ] **3.4** Remove `contextunity-ext-newsengine` from consumer project dependencies.

## 6. User Review Required

> [!IMPORTANT]
> **Option A vs Option B**. News_engine is 100% graph code. Should it become a Router internal plugin (Option A — simpler, keeps imperative Python) or be fully replaced by manifest YAML (Option B — cleaner, zero domain code in Router)?

> [!IMPORTANT]
> **Dependency**: This plan is blocked by [Unified Graph Compiler](../../router/high_graph_compiler.md). The custom builder must handle real LLM calls before migration can begin.

> [!WARNING]
> **Graph complexity**. News_engine has iteration patterns (10 categories × reporters). Need to verify the custom builder can express this, or if it needs extending for loop/fan-out semantics.
