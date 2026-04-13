# ContextUnity Master Roadmap

> **Status**: ACTIVE
> **Purpose**: Global roadmap mapping all pending architectural plans by execution phases.
> **Last Updated**: 2026-04-13

---

## Phase 1: Router Architecture, Security & Extension Integration
**Current Focus (Branch `feature/router-unified-graph-architecture`)**: Transitioning ContextRouter to a manifest-driven, "security-by-construction" compiler architecture, establishing strict extension boundaries, and hardening execution capabilities.

### 1A: Router Unified Architecture
- [`router/high_unified_graph_architecture.md`](./router/high_unified_graph_architecture.md) — Core vision and system design for the compiler.
- [`router/high_graph_compiler.md`](./router/high_graph_compiler.md) — Implementation details for building dynamic LangGraph states from YAML manifests.
- [`router/high_router_plugin_system.md`](./router/high_router_plugin_system.md) — Enforcing plugin sandboxing and capability attenuation.
- [`router/high_autonomous_graph_generation.md`](./router/high_autonomous_graph_generation.md) — Allowing swarms and agents to generate and execute graphs safely.

### 1B: Extension & Integration Boundaries
- [`_extensions/commerce/high_manifest_integration.md`](./_extensions/commerce/high_manifest_integration.md) — Connecting detached commerce graphs back as YAML manifests/plugins.
- [`_extensions/news_engine/high_manifest_integration.md`](./_extensions/news_engine/high_manifest_integration.md) — Connecting detached news engine graphs.

---

## Phase 2: Core Platform & Infrastructure Hardening
**Focus**: Deployment stability, testing observability, systemic configuration pipelines.

- [`_platform/high_deployment_orchestration.md`](./_platform/high_deployment_orchestration.md)
- [`_platform/high_systemd_deployment_architecture.md`](./_platform/high_systemd_deployment_architecture.md) — Unified 3-Tier Configuration, Idempotent Deploys, Graceful Shutdown.
- [`_platform/mid_git_culture.md`](./_platform/mid_git_culture.md)
- [`_platform/high_ecosystem_integration_tests.md`](./_platform/high_ecosystem_integration_tests.md)
- [`_platform/high_service_mesh_tailscale.md`](./_platform/high_service_mesh_tailscale.md)

---

## Phase 3: Service-Specific Enhancements
### 3A: Core Service Improvements
**Focus**: Increasing performance bounds and adding specialized sub-systems for active services.

- [`brain/duckdb_analytical_engine.md`](./brain/duckdb_analytical_engine.md) — Embedded columnar analytics via DuckDB.
- [`brain/high_adaptive_agent_memory.md`](./brain/high_adaptive_agent_memory.md) — Expanding epistemic knowledge graph capabilities.
- [`brain/high_flat_memory_architecture.md`](./brain/high_flat_memory_architecture.md) — Flat Memory: unified episodic, semantic, procedural, working memory with Q-values.
- [`shield/high_rust_pyo3_performance_core.md`](./shield/high_rust_pyo3_performance_core.md) — Replacing high-throughput validation bottlenecks with Rust extensions.
- [`worker/high_project_migration_overlay.md`](./worker/high_project_migration_overlay.md) — Cross-version migration tools in the worker layer.
- [`router/high_drop_langchain.md`](./router/high_drop_langchain.md) — Reducing dependency footprint from heavy Langchain core structures.
- [`router/high_autonomous_model_distillation.md`](./router/high_autonomous_model_distillation.md) — Teacher-Student LoRA distillation, vLLM hot-swap, autonomous model training.

### 3B: Security Mitigations & Hardening
- [`router/high_security_mitigation.md`](./router/high_security_mitigation.md) — Mitigations for router execution (token enforcement, RAG injection, rate limits).
- [`shield/high_security_mitigation.md`](./shield/high_security_mitigation.md) — Core token, secret, and policy mitigations.
- [`_platform/high_postgres_production_hardening.md`](./_platform/high_postgres_production_hardening.md)
- [`view/high_view_security_mitigation.md`](./view/high_view_security_mitigation.md) — UI and dashboard authentication mitigations.
- [`zero/high_security_mitigation.md`](./zero/high_security_mitigation.md) — Data masking and privacy mitigation plans.
- [`worker/high_worker_sandboxes.md`](./worker/high_worker_sandboxes.md) — Implementation of `ExecuteCode` sandbox (Nsjail/bubblewrap) for unsafe code.
- [`shield/high_secrets_vault_and_encryption.md`](./shield/high_secrets_vault_and_encryption.md) — Centralized secrets proxy mechanism.
- [`zero/high_zero_trust_egress_proxy.md`](./zero/high_zero_trust_egress_proxy.md) — Isolating agent egress traffic.
- [`_platform/high_platform_security_and_licensing.md`](./_platform/high_platform_security_and_licensing.md) — Ecosystem-wide protection policies.

---

## Phase 4: Developer Experience (DX), View & Tooling
**Focus**: Expanding user interfaces, context control, local development, and distribution.

- [`view/high_autonomous_control_panel.md`](./view/high_autonomous_control_panel.md)
- [`view/high_enterprise_analytics_platform.md`](./view/high_enterprise_analytics_platform.md)
- [`view/mid_agent_profile_management.md`](./view/mid_agent_profile_management.md)
- [`workshop/high_contextdocs_mcp_server.md`](./workshop/high_contextdocs_mcp_server.md)
- [`workshop/high_pipeline_factory_and_compiler.md`](./workshop/high_pipeline_factory_and_compiler.md)
- [`workshop/high_project_registration_and_sync.md`](./workshop/high_project_registration_and_sync.md)
- [`workshop/high_rag_settings_evaluation_framework.md`](./workshop/high_rag_settings_evaluation_framework.md)
- [`_platform/high_graceful_degradation.md`](./_platform/high_graceful_degradation.md) — **Local Supervisor**: local dev mode, SQLite-vec, purely asyncio worker, single-binary (Nano).
- [`_platform/unified_cli.md`](./_platform/unified_cli.md) — Unified CLI (`contextunity`) for platform and local dev orchestration.

---

## Phase 5: Future Domains & Legacy Capabilities
**Focus**: Long-term R&D, spatial intelligence, voice interfaces, and extended domain features.

- [`_platform/high_openfang_a2a_bridge.md`](./_platform/high_openfang_a2a_bridge.md)
- [`spatial/concept_geospatial_intelligence.md`](./spatial/concept_geospatial_intelligence.md)
- [`spatial/high_google_voice_personal_assistant.md`](./spatial/high_google_voice_personal_assistant.md)
- [`spatial/high_voice_ai_livekit_telephony.md`](./spatial/high_voice_ai_livekit_telephony.md)
- [`spatial/mid_spatial_indexing.md`](./spatial/mid_spatial_indexing.md)
- [`_extensions/commerce/product_creation_graph.md`](./_extensions/commerce/product_creation_graph.md)
- [`_extensions/commerce/price_list_manager.md`](./_extensions/commerce/price_list_manager.md)
- [`_extensions/commerce/lexicon-content-generation.md`](./_extensions/commerce/lexicon-content-generation.md)
