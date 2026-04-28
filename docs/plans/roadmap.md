# ContextUnity Master Roadmap

> **Status**: ACTIVE
> **Purpose**: Global roadmap mapping all pending architectural plans by execution phases.
> **Last Updated**: 2026-04-27
> **Current Focus**: Commerce PIM + Brain Flat Memory + Worker prerequisites
> **Schema**: `contextunity/v1alpha5` — manifest tools contract complete

---

## Phase 1: Router Graph Compiler (Core Bundle) — ✅ COMPLETE

> **Branch**: `feature/manifest-tools-contract` (ready to merge → `main`)
> **Status**: ✅ CORE COMPLETE — Compiler Phases 1–8 delivered, schema v1alpha5

All core compiler phases are delivered. The Router is fully manifest-driven with 8 YAML templates, 30+ platform tools, and `make_secure_node()` wrapping every compiled node.

### 1A: Graph Compiler Phases 1–8 ✅

- [`router/high_unified_graph_architecture.md`](./router/high_unified_graph_architecture.md) — Master coordination, governing principles, decision matrix — **✅ COMPLETE**
- [`router/done/high_graph_compiler.md`](./router/done/high_graph_compiler.md) — Core spec — node types, `PlatformToolRegistry`, config hierarchy, templates, security DoD — **✅ COMPLETE**
- [`router/high_manifest_tools_contract.md`](./router/high_manifest_tools_contract.md) — inline graph source, namespaced `tool_binding`, unified `tool_result` events — **✅ COMPLETE**

### 1B: Brain Flat Memory — Phases A–B

Blackboard records and experience memory that the Graph Compiler's `PlatformToolRegistry` depends on (`brain_blackboard_*`, `brain_experience_*` tools). Q-value credit assignment for agent learning.

- [`brain/high_flat_memory_architecture.md`](./brain/high_flat_memory_architecture.md) — Blackboard ✅, Q-values ⭕, episodic/semantic/procedural/working memory ⭕

### 1C: Worker Prerequisites

The Worker services needed for Flat Memory TTL pruning, synthesis workflows, and `worker_execute_code` sandbox:

- [`worker/high_worker_sandboxes.md`](./worker/high_worker_sandboxes.md) — `ExecuteCode` sandbox (nsjail/bubblewrap) for safe code execution
- [`worker/high_project_migration_overlay.md`](./worker/high_project_migration_overlay.md) — Cross-version migration tooling

### 1D: Extension Migration ⭕

> Commerce Phases 1–3 complete (multi-graph manifest, federated tool handlers). News Engine migration complete (Option B — removed from monorepo, content tools wired as platform tools).

- [`_extensions/commerce/high_manifest_integration.md`](./_extensions/commerce/high_manifest_integration.md) — **Phase 4 remaining**: Worker workflows via manifest
- [`_extensions/news/done/high_manifest_integration.md`](./_extensions/news/done/high_manifest_integration.md) — **✅ COMPLETE** (Option B)

### Compiler Completion Summary

```
1. ✅ Compiler Phase 1 (Core Node Executors)         ←── llm, federated, platform executors
   + ✅ Brain Phase A (Blackboard + RPCs)             ←── WriteBlackboard, ReadBlackboard, RLS
2. ✅ Compiler Phase 2 (PlatformToolRegistry)         ←── 30+ Brain/Shield/Zero/Worker/Router tools
3. ✅ Compiler Phase 3 (Config + State Routing)
4. ✅ Compiler Phase 4 (Template System)              ←── 8 YAML templates
5. ✅ Compiler Phase 5–5e (Internal Graph Migration)  ←── RAG + SQL → retrieval_augmented, RLM, content tools
6. ✅ Compiler Phase 6 (Unified retrieval_augmented)
7. ✅ Compiler Phase 7 (Documentation)
8. ✅ Compiler Phase 8 (Multi-Graph Manifest v1alpha5)
9. ✅ Manifest Tools Contract (inline graph source, namespaced tool_binding, tool_result events)
```

---

## Phase 2: Core Platform & Infrastructure Hardening

**Focus**: Deployment stability, testing, configuration pipelines. Can proceed in parallel.

- [`_platform/high_systemd_deployment_architecture.md`](./_platform/high_systemd_deployment_architecture.md) — Unified 3-Tier Configuration, Idempotent Deploys
- [`_platform/mid_git_culture.md`](./_platform/mid_git_culture.md)
- [`_platform/mid_ecosystem_integration_tests.md`](./_platform/mid_ecosystem_integration_tests.md)
- [`_platform/high_service_mesh_tailscale.md`](./_platform/high_service_mesh_tailscale.md)
- [`_platform/high_gdpr_compliance_hardening.md`](./_platform/high_gdpr_compliance_hardening.md)

---

## Phase 3: Independent Enhancement Tracks

Can be executed in parallel — no blocking dependencies.

### 3A: Router Enhancements (Independent)

- [`router/high_drop_langchain.md`](./router/high_drop_langchain.md) — Remove langchain-core, keep langgraph. **No blocking dependencies** — can ship anytime.
- [`router/high_search_data_source.md`](./router/high_search_data_source.md) — Search as a data source

### 3B: Brain Enhancements

- [`brain/duckdb_analytical_engine.md`](./brain/duckdb_analytical_engine.md) — Embedded columnar analytics via DuckDB. Offloads OLAP from hot Postgres.
- [`brain/high_adaptive_agent_memory.md`](./brain/high_adaptive_agent_memory.md) — Implementation reference for Flat Memory phases (retained for code patterns).

### 3C: Service Security Hardening

- [`shield/high_security_mitigation.md`](./shield/high_security_mitigation.md) — Core token, secret, and policy mitigations
- [`shield/high_rust_pyo3_performance_core.md`](./shield/high_rust_pyo3_performance_core.md) — Replacing bottlenecks with Rust extensions
- [`shield/high_secrets_vault_and_encryption.md`](./shield/high_secrets_vault_and_encryption.md) — Centralized secrets proxy
- [`shield/high_service_hardening.md`](./shield/high_service_hardening.md) — Shield service hardening
- [`_platform/high_postgres_production_hardening.md`](./_platform/high_postgres_production_hardening.md)
- [`view/high_view_security_mitigation.md`](./view/high_view_security_mitigation.md) — Dashboard authentication
- [`zero/high_security_mitigation.md`](./zero/high_security_mitigation.md) — Data masking and privacy
- [`zero/high_zero_trust_egress_proxy.md`](./zero/high_zero_trust_egress_proxy.md) — Agent egress isolation
- [`_platform/high_platform_security_and_licensing.md`](./_platform/high_platform_security_and_licensing.md)
- [`router/high_security_hardening.md`](./router/high_security_hardening.md) — Router security hardening

---

## Phase 4: Deferred (Blocked by Brain Flat Memory)

These require working Flat Memory before they can start.

- [`router/high_autonomous_graph_generation.md`](./router/high_autonomous_graph_generation.md) — Self-evolving agents. **Blocked by**: Brain Flat Memory Phase B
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
- [`_platform/mid_graceful_degradation.md`](./_platform/mid_graceful_degradation.md) — Local Supervisor, SQLite-vec, Nano mode
- [`_platform/unified_cli.md`](./_platform/unified_cli.md) — Unified CLI (`contextunity`)
- [`_platform/mid_local_execution_mode.md`](./_platform/mid_local_execution_mode.md) — Local execution mode
- [`_platform/mid_sqlite_vec_local_dev.md`](./_platform/mid_sqlite_vec_local_dev.md) — SQLite-vec for local dev

---

## Phase 6: Future Domains & Extended Capabilities

- [`_platform/low_openfang_a2a_bridge.md`](./_platform/low_openfang_a2a_bridge.md) — OpenFang A2A Bridge
- [`spatial/concept_geospatial_intelligence.md`](./spatial/concept_geospatial_intelligence.md)
- [`spatial/high_google_voice_personal_assistant.md`](./spatial/high_google_voice_personal_assistant.md)
- [`spatial/high_voice_ai_livekit_telephony.md`](./spatial/high_voice_ai_livekit_telephony.md)
- [`spatial/mid_spatial_indexing.md`](./spatial/mid_spatial_indexing.md)
- [`_extensions/commerce/product_creation_graph.md`](./_extensions/commerce/product_creation_graph.md)
- [`_extensions/commerce/price_list_manager.md`](./_extensions/commerce/price_list_manager.md)
- [`_extensions/commerce/lexicon-content-generation.md`](./_extensions/commerce/lexicon-content-generation.md)
- [`_extensions/commerce/high_wiki_taxonomy_pim_crosslinks.md`](./_extensions/commerce/high_wiki_taxonomy_pim_crosslinks.md)
