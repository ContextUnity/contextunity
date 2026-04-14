# ContextUnity Master Roadmap

> **Status**: ACTIVE
> **Purpose**: Global roadmap mapping all pending architectural plans by execution phases.
> **Last Updated**: 2026-04-14
> **Current Focus**: Router Graph Compiler + Brain Flat Memory + Worker prerequisites
> **Phase 1A Progress**: Compiler Phase 1 core executors done (llm, federated, platform). Dead graphs cleaned (analytics, self_healing, tool_executor). `custom/` → `compiler/` rename done.

---

## Phase 1: Router Graph Compiler (Core Bundle)

> **Branch**: `feature/router-unified-graph-architecture`
> **Status**: IN PROGRESS

These plans are **tightly coupled** and must ship together — the compiler needs Brain RPCs for platform tools, and Brain needs the compiler's node system for memory auto-injection.

### 1A: Graph Compiler Phases 1–3

Build the declarative compiler that turns YAML manifests into LangGraph `StateGraph` objects. Security items from the [absorbed Security Mitigation plan](./router/done/high_security_mitigation.md) are tracked as per-phase DoD gates **inside** the compiler spec.

- [`router/high_unified_graph_architecture.md`](./router/high_unified_graph_architecture.md) — Master coordination, governing principles, decision matrix
- [`router/high_graph_compiler.md`](./router/high_graph_compiler.md) — **Core spec** — node types, `PlatformToolRegistry`, config hierarchy, templates, security DoD (Phases 1–6)

### 1B: Brain Flat Memory — Phases A–B

Blackboard records and experience memory that the Graph Compiler's `PlatformToolRegistry` depends on (`brain_blackboard_*`, `brain_experience_*` tools). Q-value credit assignment for agent learning.

- [`brain/high_flat_memory_architecture.md`](./brain/high_flat_memory_architecture.md) — Blackboard, Q-values, episodic/semantic/procedural/working memory

### 1C: Worker Prerequisites

The Worker services needed for Flat Memory TTL pruning, synthesis workflows, and `worker_execute_code` sandbox:

- [`worker/high_worker_sandboxes.md`](./worker/high_worker_sandboxes.md) — `ExecuteCode` sandbox (nsjail/bubblewrap) for safe code execution
- [`worker/high_project_migration_overlay.md`](./worker/high_project_migration_overlay.md) — Cross-version migration tooling

### 1D: Extension Migration (Blocked by Compiler Phase 4)

> ⚠️ **Dependency**: Domain graphs (`commerce/`, `news_engine/`, `rag_retrieval/`, `sql_analytics/`) currently live inside Router at `cortex/graphs/`. They **cannot be removed** until the compiler's template system (Phase 4) can load and compile their manifest equivalents. The extension plans describe the full migration path.

- [`_extensions/commerce/high_manifest_integration.md`](./_extensions/commerce/high_manifest_integration.md) — Commerce graphs → manifest templates
- [`_extensions/news_engine/high_manifest_integration.md`](./_extensions/news_engine/high_manifest_integration.md) — News Engine graphs → manifest templates

### Implementation Order (within Phase 1)

```
1. ✅ Compiler Phase 1 (Core Node Executors)    ←── DONE: llm, federated, platform executors
   + ✅ Brain Phase A (Blackboard + RPCs)        ←── DONE: WriteBlackboard, ReadBlackboard, RLS
   ↓
2. Compiler Phase 2 (PlatformToolRegistry)      ←── registers Brain/Shield/Zero/Worker tools
   + Brain Phase B (Experience Memory)           ←── brain_experience_query/record
   ↓
3. Compiler Phase 3 (Config + State Routing)
   + Brain Phase C (Compiler Memory Injection)   ←── pipeline: memory: true
   ↓
4. Compiler Phase 4 (Template System)            ←── UNLOCK: extension manifest migration
   + Extension Manifest Migration                ←── commerce + news → YAML templates
   + DELETE cortex/graphs/{commerce,news_engine}  ←── Router no longer owns domain graphs
   ↓
5. Compiler Phase 5 (Internal Graph Migration)   ←── rag_retrieval + sql_analytics → templates
   + DELETE cortex/graphs/{rag_retrieval,sql_analytics}
```

---

## Phase 2: Core Platform & Infrastructure Hardening

**Focus**: Deployment stability, testing, configuration pipelines. Can proceed in parallel with Phase 1 where independent.

- [`_platform/high_deployment_orchestration.md`](./_platform/high_deployment_orchestration.md)
- [`_platform/high_systemd_deployment_architecture.md`](./_platform/high_systemd_deployment_architecture.md) — Unified 3-Tier Configuration, Idempotent Deploys
- [`_platform/mid_git_culture.md`](./_platform/mid_git_culture.md)
- [`_platform/high_ecosystem_integration_tests.md`](./_platform/high_ecosystem_integration_tests.md)
- [`_platform/high_service_mesh_tailscale.md`](./_platform/high_service_mesh_tailscale.md)

---

## Phase 3: Independent Enhancement Tracks

Can be executed in parallel or after Phase 1 — no blocking dependencies.

### 3A: Router Enhancements (Independent)

- [`router/high_drop_langchain.md`](./router/high_drop_langchain.md) — Remove langchain-core, keep langgraph. **No blocking dependencies** — can ship anytime.

### 3B: Brain Enhancements

- [`brain/duckdb_analytical_engine.md`](./brain/duckdb_analytical_engine.md) — Embedded columnar analytics via DuckDB. Offloads OLAP from hot Postgres.
- [`brain/high_adaptive_agent_memory.md`](./brain/high_adaptive_agent_memory.md) — Implementation reference for Flat Memory phases (retained for code patterns).

### 3C: Service Security Hardening

- [`shield/high_security_mitigation.md`](./shield/high_security_mitigation.md) — Core token, secret, and policy mitigations
- [`shield/high_rust_pyo3_performance_core.md`](./shield/high_rust_pyo3_performance_core.md) — Replacing bottlenecks with Rust extensions
- [`shield/high_secrets_vault_and_encryption.md`](./shield/high_secrets_vault_and_encryption.md) — Centralized secrets proxy
- [`_platform/high_postgres_production_hardening.md`](./_platform/high_postgres_production_hardening.md)
- [`view/high_view_security_mitigation.md`](./view/high_view_security_mitigation.md) — Dashboard authentication
- [`zero/high_security_mitigation.md`](./zero/high_security_mitigation.md) — Data masking and privacy
- [`zero/high_zero_trust_egress_proxy.md`](./zero/high_zero_trust_egress_proxy.md) — Agent egress isolation
- [`_platform/high_platform_security_and_licensing.md`](./_platform/high_platform_security_and_licensing.md)

---

## Phase 4: Deferred (Blocked by Phase 1)

These require a working compiler + Flat Memory before they can start.

- [`router/high_autonomous_graph_generation.md`](./router/high_autonomous_graph_generation.md) — Self-evolving agents, Phase 7 of compiler. **Blocked by**: Compiler Phases 1–3
- [`router/high_autonomous_model_distillation.md`](./router/high_autonomous_model_distillation.md) — Teacher-Student LoRA pipeline. **Blocked by**: Flat Memory Phase B (Q-values as training signal)

---

## Phase 5: Developer Experience, View & Tooling

- [`view/high_autonomous_control_panel.md`](./view/high_autonomous_control_panel.md)
- [`view/high_enterprise_analytics_platform.md`](./view/high_enterprise_analytics_platform.md)
- [`view/mid_agent_profile_management.md`](./view/mid_agent_profile_management.md)
- [`workshop/high_contextdocs_mcp_server.md`](./workshop/high_contextdocs_mcp_server.md)
- [`workshop/high_pipeline_factory_and_compiler.md`](./workshop/high_pipeline_factory_and_compiler.md)
- [`workshop/high_project_registration_and_sync.md`](./workshop/high_project_registration_and_sync.md)
- [`workshop/high_rag_settings_evaluation_framework.md`](./workshop/high_rag_settings_evaluation_framework.md)
- [`_platform/high_graceful_degradation.md`](./_platform/high_graceful_degradation.md) — Local Supervisor, SQLite-vec, Nano mode
- [`_platform/unified_cli.md`](./_platform/unified_cli.md) — Unified CLI (`contextunity`)

---

## Phase 6: Future Domains & Extended Capabilities

- [`_platform/high_openfang_a2a_bridge.md`](./_platform/high_openfang_a2a_bridge.md)
- [`spatial/concept_geospatial_intelligence.md`](./spatial/concept_geospatial_intelligence.md)
- [`spatial/high_google_voice_personal_assistant.md`](./spatial/high_google_voice_personal_assistant.md)
- [`spatial/high_voice_ai_livekit_telephony.md`](./spatial/high_voice_ai_livekit_telephony.md)
- [`spatial/mid_spatial_indexing.md`](./spatial/mid_spatial_indexing.md)
- [`_extensions/commerce/product_creation_graph.md`](./_extensions/commerce/product_creation_graph.md)
- [`_extensions/commerce/price_list_manager.md`](./_extensions/commerce/price_list_manager.md)
- [`_extensions/commerce/lexicon-content-generation.md`](./_extensions/commerce/lexicon-content-generation.md)
