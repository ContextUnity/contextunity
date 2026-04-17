# News Engine Manifest Integration — Declarative Graph Migration

**Initiative**: extensions/news_engine → manifest-driven integration
**Priority**: High
**Status**: ✅ Done — Option B chosen

**Master Plan:** [Unified Graph Architecture](../../router/high_unified_graph_architecture.md) — Coordination roadmap

**Related Plans:**
- [Commerce: Manifest Integration](../commerce/high_manifest_integration.md) — Analogous migration for commerce (same architectural pattern)
- [Router: Declarative YAML Plugin Architecture](../../router/high_router_plugin_system.md) — Plugin manifest system that provides graph capabilities
- [Router: Unified Graph Compiler](../../router/high_graph_compiler.md) — Unified manifest-driven graph compiler with `router_*` platform tools
- [Unified Project Manifest](../../_platform/done/unified_project_manifest.md) — Canonical project connection contract

## 1. Context & Goal

News Engine extension (`extensions/news_engine`) is a **pure Router graph** — it contains zero Django models, zero project-side code. The entire package is `router_graph/` with LangGraph nodes (harvest, showrunner, archivist) that import `contextunity.router.*` internals.

Unlike commerce (which has both PIM and graphs), news_engine is **100% graph code**. This makes it a fundamentally different case:
- Commerce: needs package separation (PIM stays, graphs migrate to manifest)
- News Engine: the entire extension becomes unnecessary once consumer projects are manifest-driven

**Goal**: Consumer projects using news_engine graphs should connect via `contextunity.project.yaml` with `template: custom`. News_engine node implementations become `router_*` platform tools (same pattern as RAG/SQL in Phase 5). The extension is eliminated once consumer projects are manifest-driven.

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
Every node in news_engine follows the same pattern as RAG nodes — substantial business logic beyond "call LLM with prompt":
1. Load prompt from config with persona management
2. Call LLM via `model_registry` with language_tool integration
3. Process structured result with category iteration
4. Optionally call a federated tool (BiDi)

These are **`router_*` platform tools** (same architecture as `router_detect_intent`, `router_generate` in RAG). The compiler dispatches via `PlatformToolRegistry`.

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

### Option B: Full Manifest Migration via Router Platform Tools (Recommended)

News_engine node implementations become `router_*` platform tools. Consumer projects compose them via manifest:

```yaml
router:
  graph:
    template: custom
    nodes:
      - name: harvester
        type: platform
        tool_binding: router_harvest
        config:
          categories: ["technology", "environment", "culture"]
      - name: reporter
        type: platform
        tool_binding: router_generate_article
        config:
          model: openai/gpt-5-mini
          language_tool_enabled: true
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

**Pros**: Zero domain code in Router binary. Node logic preserved as `router_*` tools with validated config schemas. Consumer projects own their pipeline topology.
**Cons**: Requires Phase 5 router platform tools infrastructure.

## 4. Dependency: Production-Ready Custom Builder

Both options depend on [Router: Unified Graph Compiler](../../router/high_graph_compiler.md):
- `make_llm_node()` must execute real LLM calls
- `make_federated_node()` must execute real BiDi federated tools
- `response_format` support for structured JSON output
- `prompt_ref` resolution from manifest config

Option B additionally requires the custom builder to handle the full graph complexity that news_engine currently has (conditional edges, multi-category iteration, etc.).

## 5. Execution Steps (Embedded ToDo)

### Phase 1: Register news nodes as router_* platform tools
*~~Blocked by: [Unified Graph Compiler Phase 5](../../router/high_graph_compiler.md)~~*
- [x] **1.1** Audited all news_engine nodes — content tools registered as generic Router platform tools.
- [x] **1.2** `router_classify`, `router_generate_content`, `router_filter_content`, `router_plan_content`, `router_match_semantic` registered in `platform_tools/content.py` + wired into `register_all_platform_tools()`.
- [x] **1.3** `language_tool` confirmed as separate platform tool (`language.py`), no duplication.

### Phase 2: Migrate consumer project manifest
- [ ] **2.1** Switch consumer project (`pinkpony`) `contextunity.project.yaml` from imperative to `template: yaml:news_pipeline`. *(Pink Pony project todo)*
- [ ] **2.2** Prompts — transmit via manifest `config` or `prompt_ref`. *(Pink Pony project todo)*
- [x] **2.3** `harvest_news` + `store_news_results` pattern defined — federated tools on consumer side via `@federated_tool`.
- [ ] **2.4** Validation: pipeline produces identical output. *(Pink Pony project todo)*

### Phase 3: Cleanup
- [x] **3.1** Option B chosen: remove `extensions/news_engine/` from monorepo.
- [x] **3.2** `extensions/news_engine/` removed (empty skeleton deleted).
- [ ] ~~**3.3** If Option A: move to `services/router/plugins/news_engine/`~~ — N/A, Option B chosen.
- [ ] **3.4** Remove `contextunity-ext-newsengine` from consumer project dependencies. *(Pink Pony project todo)*

## 6. User Review Required

> [!IMPORTANT]
> **Option A vs Option B**. News_engine is 100% graph code. Should it become a Router internal plugin (Option A — simpler, keeps imperative Python) or be fully replaced by manifest YAML (Option B — cleaner, zero domain code in Router)?

> [!IMPORTANT]
> **Dependency**: This plan is blocked by [Unified Graph Compiler](../../router/high_graph_compiler.md). The custom builder must handle real LLM calls before migration can begin.

> [!WARNING]
> **Graph complexity**. News_engine has iteration patterns (10 categories × reporters). Need to verify the custom builder can express this, or if it needs extending for loop/fan-out semantics.
