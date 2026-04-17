# Unified Graph Architecture — Master Coordination Plan

> **Status**: ✅ COMPLETE — Core Architecture Delivered
> **Created**: 2026-04-13
> **Completed**: 2026-04-17
> **Priority**: HIGH
> **Scope**: ContextRouter Graph Architecture

This plan coordinated the Router's transition to a fully manifest-driven graph architecture. All core phases (1–8) are complete. Remaining work lives in subordinate plans (extension migrations, autonomous generation, LangChain removal).

---

## 1. Governing Principles

### 1.0 Security by Construction

> **The compiler cannot produce an unsecured graph.** Security is a structural property, not a configuration option.

Every node compiled by `build_custom_graph()` is unconditionally wrapped with `make_secure_node()`. There is no code path, flag, or API that bypasses this. Token attenuation, provenance tracking, tenant isolation, and prompt integrity verification are embedded in the compilation process itself.

A graph or plugin that exists in the system is, by definition, secured by all platform mechanisms: `ContextToken` (permissions + TTL + tenant + provenance), `Worker` (process isolation), `Shield` (policy enforcement + secrets), `Zero` (PII protection).

### 1.1 Plugin vs Manifest — Decision Matrix

> **Manifest YAML defines graphs. Plugins extend Router capabilities.**

These are two complementary layers with **zero overlap**. The plugin system is implemented in `core/plugins.py` (`PluginManifest`, `PluginContext`, capability-mediated access). See [Plugin Architecture](./done/high_yaml_plugins_migration.md) for history.

| Question | Answer |
|:---------|:-------|
| Need a new graph pipeline? | → Manifest YAML in `contextunity.project.yaml` |
| Need a new LLM provider? | → Plugin with `providers` capability (`plugin.yaml` + `on_load(ctx)`) |
| Need a new internal tool for graphs? | → Register in `PlatformToolRegistry` |
| Need a new external tool from a plugin? | → Plugin with `tools` capability |
| Need to customize an existing graph template? | → `overrides:` section in project manifest |
| Need async/durable operations? | → Worker workflow via manifest `worker:` section |
| Need domain-specific graph (e.g., commerce)? | → Manifest YAML owned by the extension/project, **never** a plugin |

### 1.2 Manifest Compatibility Guarantee

Consumer projects define `router.graph` as a **map of named graph entries** in their `contextunity.project.yaml`. The compiler transition was transparent:

- **Before compiler**: Router resolved `template: sql_analytics` → launched imperative Python-coded graph.
- **After compiler** (Phase 1–8): `build_custom_graph()` compiles `nodes:` and `edges:` directly from YAML → `StateGraph`. Templates are YAML files, `overrides:` deep-merge onto defaults.

**No manifest breaking changes.** The `bootstrap_django()` / `bootstrap_standalone()` SDK entry points and `SyncRouterClient` / `AsyncRouterClient` remain unchanged.

### 1.3 Manifest Versioning

Manifests declare their schema version via `apiVersion`:

```yaml
apiVersion: "contextunity/v1alpha3"
kind: "ContextUnityProject"
```

**Current state:**
- **`v1alpha1`** — original development schema. Single-graph format (backward compat preserved).
- **`v1alpha3`** — current schema. Multi-graph map format. `router.graph` is `dict[str, RouterGraph]`. Graph `id` auto-populated from map key.
- **`v1beta1`** — next milestone: schema stabilization. Backward-compatible additions only.
- **`v1`** — GA. No breaking changes. New fields additive only.

The compiler validates `apiVersion` at registration time. Unknown versions → registration rejected (fail-closed).

### 1.4 Node Type Taxonomy (canonical)

The compiler supports **three node types** and **one annotation**:

| Type | Where it runs | Compiler function | Example |
|:-----|:-------------|:-----------------|:--------|
| `llm` | Router → LLM API | `make_llm_node()` | `model_registry.create_llm()` |
| `federated` | Consumer project (BiDi gRPC) | `make_federated_node()` | execute_sql, export_products |
| `platform` | Platform service (gRPC) or Router capability | `make_platform_node()` | brain_search, shield_scan, zero_anonymize, worker_start_workflow, **router_detect_intent, router_retrieve, router_generate** |

**Annotation** (not a separate type):
- `pii_masking: true` on any `llm` node → compiler wraps the node with Zero.Anonymize (pre-LLM) and Zero.Deanonymize (post-LLM). This is a compile-time wrapper, not an independent node in the graph.

---

## 2. Architecture Overview

### 2.1 The Compiler Model

```
contextunity.project.yaml          Router Core                     Platform Services
─────────────────────────          ───────────                     ─────────────────
router:                            ┌─────────────────┐
  graph:                     ──►   │ Graph Compiler   │            ┌──────────────────┐
    gardener:                      │ (builder.py)     │       ──►  │ Brain (gRPC)     │
      template: yaml:gardener      │                  │            │  search, memory,  │
    enricher:                      │ Resolves:        │            │  KG, upsert       │
      template: yaml:enricher     │  - templates     │            └──────────────────┘
                                   │  - plugins       │            ┌──────────────────┐
  tools:                           │  - platform tools│       ──►  │ Shield (gRPC)    │
    - name: execute_sql            │  - state routing │            │  scan, policy,    │
      execution: federated         │  - security      │            │  secrets, crypto  │
                                   │    (make_secure_ │            └──────────────────┘
                                   │     node on ALL) │            ┌──────────────────┐
                                   └─────────────────┘       ──►  │ Zero (gRPC)      │
                                          │                        │  anonymize, PII   │
                                          │                        └──────────────────┘
                                          │                        ┌──────────────────┐
                                          ├──────────────────────► │ Worker (gRPC)    │
                                          │                        │  workflows, code  │
                                          │                        └──────────────────┘
                                          │                        ┌──────────────────┐
                                          └──────────────────────► │ BiDi Tool Handler│
                                                                   │ (project-side)   │
                                                                   └──────────────────┘
```

For node type taxonomy, internal tool catalog, config hierarchy, and template YAML examples — see [Graph Compiler §2–4](./done/high_graph_compiler.md).

### 2.2 RegisterManifest Flow (SDK → Compiler → Dispatcher)

When a project starts, the SDK sends the manifest to Router via gRPC:

```
Project startup (Django/Standalone)
    │
    ▼
bootstrap_django() / bootstrap_standalone()
    ├── Loads contextunity.project.yaml
    ├── Resolves prompt_refs to actual prompt strings
    ├── Registers @federated_tool handlers
    ├── Signs ContextToken (HMAC or Shield)
    │
    ▼
RegisterManifest gRPC call → Router
    │
    ▼
Router receives ManifestBundle
    ├── 1. apiVersion validation (fail-closed on unknown)
    ├── 2. Multi-graph iteration (dict[str, GraphEntry])
    ├── 3. Per-graph: Template resolution (template name → loads YAML from templates/)
    ├── 4. Per-graph: Override merge (deep-merge consumer overrides onto template)
    ├── 5. Per-graph: Federated binding validation (template nodes ↔ declared handlers)
    ├── 6. Per-graph: Schema validation (Pydantic, fail-closed)
    ├── 7. Per-graph: Compilation (build_from_template() → LangGraph StateGraph)
    ├── 8. Per-graph: Security wrapping (make_secure_node() on EVERY node)
    │
    ▼
Dispatcher registers all compiled graphs as routing targets
    └── Token permissions (graph:{graph_id}) gate access
```

### 2.3 Hot Reload

When a project re-registers with an updated manifest:

1. Router receives new `RegisterManifest` call for an already-registered `tenant`.
2. Deregisters all existing graphs and tools for that project.
3. Validates and compiles each new graph (same pipeline as above).
4. Atomically swaps: compile-first-then-register. If compilation fails, old registry untouched.
5. Hash idempotency: if manifest hash matches, skip re-registration entirely.

No Router restart required. Implemented and production-ready.

---

## 3. Delivered Architecture

### 3.1 YAML Templates (8 production templates)

| Template | File | Purpose |
|:---------|:-----|:--------|
| `retrieval_augmented` | `retrieval_augmented.yaml` | RAG pipeline (intent → retrieve → ground → generate → reflect → suggest) |
| `gardener` | `gardener.yaml` | Product normalization (fetch → deterministic + LLM classify → write) |
| `enricher` | `enricher.yaml` | Product enrichment (prepare → enrich → review) |
| `news_pipeline` | `news_pipeline.yaml` | Content harvesting + generation pipeline |
| `rlm_bulk_matcher` | `rlm_bulk_matcher.yaml` | RLM-powered bulk product matching |

Both `rag_retrieval` and `sql_analytics` template aliases resolve to `retrieval_augmented`.

### 3.2 Platform Tools (30+ registered tools)

Self-contained platform tool files in `compiler/platform_tools/`:

| Domain | Tools | Files |
|:-------|:------|:------|
| **Router (universal)** | extract, intent, retrieve, generate, ground, reflect, suggest, no_results, visualize, rlm, content (7 content tools), synthesizer, formatter | Top-level `.py` files |
| **Router (SQL)** | sql_plan, sql_verify | `sql/` subdirectory |
| **Brain** | search, memory_read/write, blackboard_read/write, kg_query, upsert | `brain.py` |
| **Shield** | scan, evaluate_policy, check_compliance, record_audit, encrypt, decrypt | `shield.py` |
| **Zero** | anonymize, deanonymize, scan_pii, process_prompt | `zero.py` |
| **Worker** | start_workflow, get_status, execute_code, register_schedules | `worker.py` |
| **Text** | language_tool | `language.py` |
| **Web** | web_search | `web_search.py` |

### 3.3 Test Coverage

609 unit tests passing, 1 skipped (as of 2026-04-17). Zero regressions across all refactoring phases.

---

## 4. Phase Execution Summary

```mermaid
graph TD
    P1["Phase 1: Core Node Executors ✅"]
    P2["Phase 2: Platform Tool Registry ✅"]
    P3["Phase 3: Config Resolution & State Routing ✅"]
    P4["Phase 4: Template System ✅"]
    P5["Phase 5: Router Platform Tools ✅"]
    P5b["Phase 5b: Universal Content Tools ✅"]
    P5c["Phase 5c: Domain Internal Refactoring ✅"]
    P5d["Phase 5d: RLM Platform Tool ✅"]
    P5e["Phase 5e: Platform Tools Restructuring ✅"]
    P6["Phase 6: Unified retrieval_augmented ✅"]
    P7["Phase 7: Documentation ✅"]
    P8["Phase 8: Multi-Graph Manifest ✅"]
    EXT["Extension Migration ⭕"]
    P9["Phase 9: Autonomous Graph Generation"]
    LC["Drop LangChain (deferred)"]

    P1 --> P2
    P2 --> P3
    P3 --> P4
    P4 --> P5
    P5 --> P5b
    P5b --> P5c
    P5b --> P5d
    P5d --> P5e
    P5c --> EXT
    P5e --> EXT
    P8 --> EXT
    P5 --> P6
    P6 --> P9
    P5b --> P7
    P5b --> P8

    style P1 fill:#a9dfbf
    style P2 fill:#a9dfbf
    style P3 fill:#a9dfbf
    style P4 fill:#a9dfbf
    style P5 fill:#a9dfbf
    style P5b fill:#a9dfbf
    style P5c fill:#a9dfbf
    style P5d fill:#a9dfbf
    style P5e fill:#a9dfbf
    style P6 fill:#a9dfbf
    style P7 fill:#a9dfbf
    style P8 fill:#a9dfbf
    style EXT fill:#f9e79f
    style P9 fill:#f7dc6f
    style LC fill:#f9e79f
```

| Phase | Plan | Summary | Status |
|:------|:-----|:--------|:-------|
| **1–3** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 1–3 | Core node executors, platform tool registry, config resolution | ✅ |
| **4** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 4 | Template system (loader, override merge, prompt resolver) | ✅ |
| **5** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 5 | Router platform tools (`router_*`), RAG/SQL YAML templates | ✅ |
| **5b** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 5b | Universal content tools (7 tools) + domain YAML templates | ✅ |
| **5c** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 5c | Wiring cleanup — YAML-first resolution, stale agent removal | ✅ |
| **5d** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 5d | RLM platform tool (`router_rlm_process`) + `rlm_bulk_matcher.yaml` | ✅ |
| **5e** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 5e | Platform tools restructuring — self-contained files, domain separation | ✅ |
| **6** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 6 | Unified `retrieval_augmented` template (RAG + SQL aliases) | ✅ |
| **7** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 7 | Documentation (AGENTS.md, README.md, docs/website) | ✅ |
| **8** | [Graph Compiler](./done/high_graph_compiler.md) §5 Phase 8 | Multi-graph manifest (`router.graph` map, per-graph federated tools, v1alpha3) | ✅ |
| **EXT** | [Commerce](../_extensions/commerce/high_manifest_integration.md), [News Engine](../_extensions/news/done/high_manifest_integration.md) | Domain extensions → manifest-driven | ⭕ |
| **9** | [Autonomous Generation](./high_autonomous_graph_generation.md) | Meta-planner, task DAG, swarm | Planned |
| **⊥** | [Drop LangChain](./high_drop_langchain.md) | Deferred, independent track | Deferred |

---

## 5. Remaining Work (Owned by Subordinate Plans)

### 5.1 Commerce Extension Migration ⭕

**Owner**: [Commerce: Manifest Integration](../_extensions/commerce/high_manifest_integration.md)

- Phases 1–3 complete: multi-graph manifest, federated tool handlers, `router_graph/` removed, zero Router deps.
- **Remaining**:
  - [ ] **2.5** Integration validation: federated tools execute correctly end-to-end via BiDi (needs live services).
  - [ ] **Phase 4** Worker workflows via manifest (gardener/enricher/matcher schedules → Temporal).

### 5.2 News Engine Migration ✅

**Owner**: [News Engine: Manifest Integration](../_extensions/news/done/high_manifest_integration.md)

- Option B chosen and executed: extension removed from monorepo. Content tools wired as Router platform tools. Consumer migration → Pink Pony project.
- **Remaining** (Pink Pony project scope):
  - [ ] Switch `pinkpony` manifest from imperative to `template: yaml:news_pipeline`.
  - [ ] Remove `contextunity-ext-newsengine` from project dependencies.

### 5.3 Autonomous Graph Generation

**Owner**: [Autonomous Graph Generation](./high_autonomous_graph_generation.md)

Meta-planner, task DAG, dynamic graph synthesis. Future roadmap.

### 5.4 Drop LangChain

**Owner**: [Drop LangChain](./high_drop_langchain.md)

Native SDK migration. Deferred, independent track.

---

## 6. Alignment with Canonical Contract

This architecture is fully aligned with the [Unified Project Manifest](../_platform/done/unified_project_manifest.md):

| Manifest concept | Implementation |
|:---|:---|
| `router.graph.<name>.template` | Compiler resolves template → nodes/edges → StateGraph |
| `router.graph.<name>.overrides` | Deep-merge per-node config onto template defaults |
| `router.graph.<name>.federated_tools` | Scoped per-graph tool bindings (compile-time validated) |
| `template: custom` with `nodes[]` / `edges[]` | Project defines full graph topology |
| `worker.mode: durable-orchestrator` | Batch API → Worker workflows (not graph nodes) |
| SDK `register_and_start()` | Manifest compilation → bundle → RegisterManifest gRPC |

### Project Integration Example (v1alpha3 Multi-Graph)

A commerce project using multiple graph templates:

```yaml
apiVersion: "contextunity/v1alpha3"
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
  default_graph: cu-rag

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
    rlm-matcher:
      template: "yaml:rlm_bulk_matcher"
      overrides:
        defaults:
          model: rlm/gpt-5-mini
      federated_tools:
        export_matcher_brands:
          handler: "commerce.matcher.export_matcher_brands"
        run_brand_matching_loop:
          handler: "commerce.matcher.brand_matching_loop"
        report_final_stats:
          handler: "commerce.matcher.report_stats"

    # ── RAG Chat ──
    cu-rag:
      template: "yaml:retrieval_augmented"
      federated_tools:
        search_catalog:
          handler: "commerce.search.catalog_search"

    # ── SQL Analytics ──
    analytics:
      template: sql_analytics
      federated_tools:
        execute_sql:
          handler: "commerce.analytics.run_sql"
```

Each graph is independently compiled, secured, and registered. The `default_graph` determines which graph handles requests when no explicit graph ID is specified.

---

## 7. Subordinate Plans Index

| Plan | Status | Location |
|:-----|:-------|:---------|
| Graph Compiler (Phases 1–8) | ✅ Done | [done/high_graph_compiler.md](./done/high_graph_compiler.md) |
| Commerce Manifest Integration | ⭕ Phase 4 pending | [_extensions/commerce/high_manifest_integration.md](../_extensions/commerce/high_manifest_integration.md) |
| News Engine Manifest Integration | ✅ Done (Option B) | [_extensions/news/done/high_manifest_integration.md](../_extensions/news/done/high_manifest_integration.md) |
| Autonomous Graph Generation | Planned | [high_autonomous_graph_generation.md](./high_autonomous_graph_generation.md) |
| Autonomous Model Distillation | Planned | [high_autonomous_model_distillation.md](./high_autonomous_model_distillation.md) |
| Brain: Flat Memory Architecture | Active | [brain/high_flat_memory_architecture.md](../brain/high_flat_memory_architecture.md) |
| Drop LangChain | Deferred | [high_drop_langchain.md](./high_drop_langchain.md) |

**Absorbed Plans (archived in `done/`):**
- ~~high_security_mitigation.md~~ — Security items absorbed as per-phase Security DoD in Graph Compiler
- ~~mid_manifest_graph_selection.md~~ — Dynamic Sub-Graph Injection merged into §2.2
- ~~high_yaml_plugins_migration.md~~ — Plugin architecture superseded by manifest templates
