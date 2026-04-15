# Unified Graph Architecture — Master Coordination Plan

> **Status**: ACTIVE — Master Plan
> **Created**: 2026-04-13
> **Priority**: HIGH
> **Scope**: ContextRouter Graph Architecture

This is the **coordination plan** for the Router's transition to a fully manifest-driven graph architecture. It defines governing principles, links subordinate plans, and tracks the overall execution order.

For detailed specifications — node types, config hierarchy, internal tool catalog, template YAML examples, and phased ToDo checklists — refer to the [Graph Compiler](./high_graph_compiler.md).

**Subordinate Plans:**
- [Router: Graph Compiler](./high_graph_compiler.md) — Core compiler specification (Phases 1–6, node types, config, templates, security DoD)
- [Router: Autonomous Graph Generation](./high_autonomous_graph_generation.md) — Self-evolving agents, dynamic graph synthesis (Phase 7)
- [Router: Drop LangChain](./high_drop_langchain.md) — Native SDK migration (deferred, independent track)
- [Commerce: Manifest Integration](../_extensions/commerce/high_manifest_integration.md) — Commerce extension migration
- [News Engine: Manifest Integration](../_extensions/news_engine/high_manifest_integration.md) — News Engine extension migration
- [Brain: Flat Memory Architecture](../brain/high_flat_memory_architecture.md) — Shared cognitive space, Q-learning, Blackboard pattern
- [Router: Autonomous Model Distillation](./high_autonomous_model_distillation.md) — Teacher-Student LoRA pipeline, vLLM hot-swap, experience-driven fine-tuning

**Absorbed Plans:**
- ~~[high_security_mitigation.md](./done/high_security_mitigation.md)~~ — All security items absorbed as per-phase Security DoD in [Graph Compiler](./high_graph_compiler.md)
- ~~[mid_manifest_graph_selection.md](./done/mid_manifest_graph_selection.md)~~ — Dynamic Sub-Graph Injection (content merged here, §2.2)
- ~~[high_yaml_plugins_migration.md](./done/high_yaml_plugins_migration.md)~~ — Plugin architecture (plugin-as-graph model superseded by manifest templates; provider/tool extension concept retained in §1.1)
- ~~[mid_rag_manifest_migration.md](.)~~ — RAG Template Migration (content inlined into [Graph Compiler](./high_graph_compiler.md) Phase 4–5)

---

## 1. Governing Principles

### 1.0 Security by Construction

> **The compiler cannot produce an unsecured graph.** Security is a structural property, not a configuration option.

Every node compiled by `build_custom_graph()` is unconditionally wrapped with `make_secure_node()`. There is no code path, flag, or API that bypasses this. Token attenuation, provenance tracking, tenant isolation, and prompt integrity verification are embedded in the compilation process itself.

A graph or plugin that exists in the system is, by definition, secured by all platform mechanisms: `ContextToken` (permissions + TTL + tenant + provenance), `Worker` (process isolation), `Shield` (policy enforcement + secrets), `Zero` (PII protection).

### 1.1 Plugin vs Manifest — Decision Matrix

> **Manifest YAML defines graphs. Plugins extend Router capabilities.**

These are two complementary layers with **zero overlap**. See [Plugin System](./high_router_plugin_system.md) for plugin architecture, [Graph Compiler §2](./high_graph_compiler.md) for manifest node types.

| Question | Answer |
|:---------|:-------|
| Need a new graph pipeline? | → Manifest YAML in `contextunity.project.yaml` |
| Need a new LLM provider? | → Plugin with `providers` capability |
| Need a new internal tool for graphs? | → Plugin with `tools` capability, or register in `PlatformToolRegistry` |
| Need to customize an existing graph template? | → `overrides:` section in project manifest |
| Need async/durable operations? | → Worker workflow via manifest `worker:` section |
| Need domain-specific graph (e.g., commerce)? | → Manifest YAML owned by the extension/project, **never** a plugin |

### 1.2 Manifest Compatibility Guarantee

Consumer projects that already define `router.graph` in their `contextunity.project.yaml` are in the **target format**. The compiler transition is transparent:

- **Before compiler**: Router resolves `template: sql_analytics` → launches imperative Python-coded graph. Manifest `nodes:` and `edges:` serve as a declarative contract only.
- **After compiler** (Phase 1–3): `build_custom_graph()` compiles `nodes:` and `edges:` directly from YAML → `StateGraph`. Templates become YAML files, `nodes:` become overrides.

**No manifest changes required.** The `bootstrap_django()` / `bootstrap_standalone()` SDK entry points and `SyncRouterClient` / `AsyncRouterClient` remain unchanged. Projects continue to use the same `contextunity.project.yaml` schema.

### 1.3 Manifest Versioning

Manifests declare their schema version via `apiVersion`:

```yaml
apiVersion: "contextunity/v1alpha1"
kind: "ContextUnityProject"
```

**Rules:**
- **`v1alpha1`** — current development schema. Breaking changes permitted with migration notes.
- **`v1beta1`** — schema stabilized after compiler Phase 3. Backward-compatible additions only.
- **`v1`** — GA. No breaking changes. New fields additive only. Old fields deprecated with 2-version grace period.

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

**Rename rationale:**
- `tool` → **`federated`**: "tool" is generic; `federated` immediately communicates that execution happens on the project side via BiDi stream.
- `internal_tool` + `worker` → **`platform`**: Both are calls to ContextUnity platform services via gRPC. The `tool_binding` prefix disambiguates: `brain_*`, `shield_*`, `zero_*`, `worker_*`, `router_*`. One compiler code path, one registry (`PlatformToolRegistry`).
- **`router_*` prefix**: Router's own domain capabilities (RAG, SQL, news, commerce nodes). Each wraps existing node business logic behind a validated config schema. Projects compose these via YAML templates.

---

## 2. Architecture Overview

### 2.1 The Compiler Model

```
contextunity.project.yaml          Router Core                     Platform Services
─────────────────────────          ───────────                     ─────────────────
router:                            ┌─────────────────┐
  graph:                     ──►   │ Graph Compiler   │            ┌──────────────────┐
    template: rag_retrieval        │ (builder.py)     │       ──►  │ Brain (gRPC)     │
    overrides:                     │                  │            │  search, memory,  │
      generator:                   │ Resolves:        │            │  KG, upsert       │
        model: anthropic/...       │  - templates     │            └──────────────────┘
        pii_masking: true          │  - plugins       │            ┌──────────────────┐
                                   │  - platform tools│       ──►  │ Shield (gRPC)    │
  tools:                           │  - state routing │            │  scan, policy,    │
    - name: execute_sql            │  - security      │            │  secrets, crypto  │
      execution: federated         │    (make_secure_ │            └──────────────────┘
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

For node type taxonomy, internal tool catalog, config hierarchy, and template YAML examples — see [Graph Compiler §2–4](./high_graph_compiler.md).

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
    ├── 2. Template resolution (template name → loads YAML from templates/)
    ├── 3. Override merge (deep-merge consumer overrides onto template)
    ├── 4. Plugin resolution (platform tool bindings → PlatformToolRegistry)
    ├── 5. Schema validation (ManifestGraphSchema Pydantic, fail-closed)
    ├── 6. Security validation (reserved names, node limits, secret refs)
    ├── 7. Compilation (build_custom_graph() → LangGraph StateGraph)
    ├── 8. Security wrapping (make_secure_node() on EVERY node)
    │
    ▼
Dispatcher registers compiled graph as routing target
    └── Token permissions (graph:{graph_id}) gate access
```

### 2.3 Hot Reload (planned)

When a project re-registers with an updated manifest (e.g., after config change):

1. Router receives new `RegisterManifest` call for an already-registered `tenant:graph_id`.
2. Validates and compiles the new graph (same pipeline as above).
3. Atomically swaps the old compiled graph for the new one in the Dispatcher registry.
4. In-flight executions on the old graph complete naturally; new requests use the new graph.
5. Old graph is dereferenced and garbage-collected.

No Router restart required. This is the target state for Phase 4+.

---

## 3. Phase Execution Order

```mermaid
graph TD
    P1["Phase 1: Core Node Executors<br/>make_llm_node, make_federated_node, make_platform_node"]
    P2["Phase 2: Platform Tool Registry<br/>PlatformToolRegistry, capability mediation"]
    P3["Phase 3: Config Resolution & State Routing<br/>3-level hierarchy, state_input_key/output_key"]
    P4["Phase 4: Template System<br/>template loader, override merge, prompt resolver"]
    P5["Phase 5: Router Platform Tools + Internal Migration<br/>router_* tools, RAG/SQL YAML templates"]
    P5b["Phase 5b: Universal Content Tools<br/>router_classify, router_generate_content, etc."]
    P5c["Phase 5c: Domain Internal Refactoring<br/>Commerce/News delegation to platform tools"]
    P5d["Phase 5d: RLM Platform Tool<br/>router_rlm_process + rlm_bulk_matcher template"]
    P6["Phase 6: Unified retrieval_augmented<br/>Multi-source fan-out, pluggable data_sources"]
    P7["Phase 7: Documentation<br/>AGENTS.md, README.md, docs/website"]
    P8["Phase 8: Multi-Graph Manifest<br/>router.graphs map, per-graph federated tools"]
    EXT["Extension Migration<br/>Commerce → manifest, News Engine → manifest"]
    P9["Phase 9: Autonomous Graph Generation<br/>Meta-planner, task DAG, swarm"]
    S["Security Overlay<br/>(parallel track)"]
    LC["Drop LangChain<br/>(deferred, independent)"]

    P1 --> P2
    P2 --> P3
    P3 --> P4
    P4 --> P5
    P5 --> P5b
    P5b --> P5c
    P5b --> P5d
    P5c --> EXT
    P5d --> EXT
    P8 --> EXT
    P5 --> P6
    P6 --> P9
    P5b --> P7
    P5b --> P8
    S -.-> |parallel| P4

    style P1 fill:#aed6f1
    style P2 fill:#aed6f1
    style P3 fill:#aed6f1
    style P4 fill:#a9dfbf
    style P5 fill:#a9dfbf
    style P5b fill:#a9dfbf
    style P5c fill:#d7bde2
    style P5d fill:#d7bde2
    style P6 fill:#d7bde2
    style P7 fill:#a9dfbf
    style P8 fill:#d7bde2
    style EXT fill:#f9e79f
    style P9 fill:#f7dc6f
    style S fill:#f5b7b1
    style LC fill:#f9e79f
```

| Phase | Detailed Plan | Summary |
|:------|:-------------|:--------|
| **1–3** ✅ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 1–3 | Core node executors, platform tool registry, config resolution |
| **4** ✅ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 4 | Template system (loader, override merge, prompt resolver) |
| **5** ✅ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 5 | Router platform tools (`router_*`), RAG/SQL YAML templates |
| **5b** ✅ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 5b | Universal content tools (7 tools) + domain YAML templates (gardener, enricher, news_pipeline) |
| **5c** ✅ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 5c | Wiring cleanup — YAML-first resolution, stale agent removal, node logic relocation to `_impl/` |
| **5d** ✅⭕ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 5d | RLM platform tool (`router_rlm_process`) + `rlm_bulk_matcher.yaml` ✅. Commerce matcher migration ⭕ (blocked by Phase 8) |
| **5e** ✅ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 5e | Platform tools restructuring — self-contained files, domain separation, locale violations removed |
| **6** | [Graph Compiler](./high_graph_compiler.md) §5 Phase 6 | Unified `retrieval_augmented` template |
| **7** ✅ | [Graph Compiler](./high_graph_compiler.md) §5 Phase 7 | Documentation (AGENTS.md, README.md, docs/website) |
| **8** | [Graph Compiler](./high_graph_compiler.md) §5 Phase 8 | Multi-graph manifest (`router.graphs` map, per-graph federated tools) |
| **EXT** | [Commerce](../_extensions/commerce/high_manifest_integration.md), [News Engine](../_extensions/news_engine/high_manifest_integration.md) | Domain extensions → manifest-driven (depends on 5d Stage 3 + 8) |
| **9** | [Autonomous Generation](./high_autonomous_graph_generation.md) | Meta-planner, task DAG, swarm |
| **∥** | [Security Overlay](./done/high_security_mitigation.md) | Parallel: prompt injection, rate limits |
| **⊥** | [Drop LangChain](./high_drop_langchain.md) | Deferred, independent track |

---

## 4. Current State & Immediate Tasks

Phase 1–5c and Phase 7 complete (2026-04-16). Phase 5d Stage 1-2 complete. Core node executors, platform tool registry, config resolution, template system, 7 universal content tools, RLM platform tool, 5 domain YAML templates, node logic relocation, comprehensive documentation, and wiring cleanup all production-ready. 517+ unit tests passing.

**Next** (ordered by priority):
- **Phase 5e**: Platform tools restructuring — fix `"Висновок"` locale violation, make tools generic and self-contained, separate federated/state concerns. Independent of Phase 8.
- **Phase 8**: Multi-graph manifest (`router.graphs` map). Required by commerce (5 graphs) and news_engine (2 graphs). **Critical path — unlocks all extension migrations.**
- **Phase 5d Stage 3**: Commerce matcher delegation to `router_rlm_process`. Blocked by Phase 8.
- **Phase 6**: Unified `retrieval_augmented` template (independent track).

**Completed cleanup** (pre-Phase 1):
- [x] Fix broken imports in Router core (remove dead references to moved code)
- [x] Move `language_tool` to `contextunity.router.modules.text` (shared utility)
- [ ] Remove hardcoded `elif template ==` blocks from `registration.py` → Phase 5.10

---

## 5. Alignment with Canonical Contract

This roadmap is fully aligned with the [Unified Project Manifest](../_platform/done/unified_project_manifest.md):

| Manifest concept | Implementation |
|:---|:---|
| `router.graphs.<name>.template` | Compiler resolves template → nodes/edges → StateGraph |
| `router.graphs.<name>.overrides` | Deep-merge per-node config onto template defaults |
| `router.graphs.<name>.federated_tools` | Scoped per-graph tool bindings (Phase 8) |
| `router.graph.nodes[]` / `edges[]` | `template: custom` — project defines full graph topology (backward compat) |
| `router.tools[*].execution: federated` | `make_federated_node()` → BiDi stream execution (legacy, migrating to per-graph) |
| `worker.mode: durable-orchestrator` | Batch API → Worker workflows (not graph nodes) |
| SDK `register_and_start()` | Manifest compilation → bundle → RegisterManifest gRPC |

### Project Integration Example

A typical consumer project using `sql_analytics` template with custom nodes:

```yaml
apiVersion: "contextunity/v1alpha1"
kind: "ContextUnityProject"
project:
  id: "my_project"
  tenant: "my_tenant"

services:
  router: { enabled: true }
  brain: { enabled: true }
  shield: { enabled: true }
  zero: { enabled: true }

router:
  graph:
    id: "analytics"
    template: "sql_analytics"
    nodes:
      - name: "planner"
        type: "llm"
        model: "openai/gpt-5-mini"
        model_secret_ref: "CU_ROUTER_PLANNER_MODEL_KEY"
        prompt_ref: "src/prompts/planner.py::PLANNER_PROMPT"
        pii_masking: true

      - name: "tool_execution"
        type: "federated"
        tool_binding: "project_sql:execute"

      - name: "verifier"
        type: "llm"
        model: "inception/mercury-2"
        model_secret_ref: "CU_ROUTER_VERIFIER_MODEL_KEY"
        pii_masking: true

    edges:
      - from: "planner"
        to: "tool_execution"
      - from: "tool_execution"
        to: "verifier"
      - from: "verifier"
        condition_key: "status"
        condition_map:
          "success": "__end__"
          "retry": "planner"

    config:
      max_retries: 2

  tools:
    - name: "project_sql"
      type: "sql"
      execution: "federated"
      config:
        read_only: true
        max_rows: 500
```

This manifest works **identically** before and after the compiler transition. The only difference is that after Phase 1–3, the Router compiles `nodes:` and `edges:` directly into a `StateGraph` instead of mapping `template: sql_analytics` to imperative Python code.
