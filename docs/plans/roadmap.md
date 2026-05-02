# ContextUnity Master Roadmap

> **Status**: ACTIVE
> **Purpose**: Global roadmap mapping all architectural plans by execution phases.
> **Last Updated**: 2026-04-28
> **Current Focus**: Brain Flat Memory + Commerce Worker Integration + Router Tool Binding Cleanup
> **Schema**: `contextunity/v1alpha5` — manifest tools contract complete

---

## Phase 1: Router Graph Compiler — ✅ COMPLETE

**Branch**: `feature/manifest-tools-contract` (merged to `main`)
**Status**: ✅ ALL 8 PHASES COMPLETE

All compiler phases delivered. Router is fully manifest-driven with 8 YAML templates, 30+ platform tools, and `make_secure_node()` wrapping every compiled node.

### Deliverables

| Phase | Description | Status |
|:------|:------------|:-------|
| Phase 1 | Core Node Executors (llm, federated, platform) | ✅ |
| Phase 2 | PlatformToolRegistry (30+ Brain/Shield/Zero/Worker/Router tools) | ✅ |
| Phase 3 | Config + State Routing | ✅ |
| Phase 4 | Template System (8 YAML templates) | ✅ |
| Phase 5-5e | Internal Graph Migration (RAG + SQL → retrieval_augmented, RLM, content tools) | ✅ |
| Phase 6 | Unified retrieval_augmented template | ✅ |
| Phase 7 | Documentation | ✅ |
| Phase 8 | Multi-Graph Manifest v1alpha5 | ✅ |
| Manifest Tools Contract | Inline graph source, namespaced tool_binding, unified tool_result events | ✅ |

### Related Plans

- [`router/high_unified_graph_architecture.md`](./router/high_unified_graph_architecture.md) — Master coordination, 8-phase plan
- [`router/high_graph_compiler.md`](./router/done/high_graph_compiler.md) — Core spec (COMPLETE)
- [`router/high_manifest_tools_contract.md`](./router/high_manifest_tools_contract.md) — Tool contract (COMPLETE)

---

## Phase 2: Brain Flat Memory Architecture — 🚧 IN PROGRESS

**Status**: Phase A (blackboard infrastructure) partially complete; Phases B-G remaining
**Blast Radius**: High (Brain, Router, Worker, Core)
**Priority**: HIGH

Blackboard records and experience memory that the Graph Compiler's `PlatformToolRegistry` depends on (`brain_blackboard_*`, `brain_experience_*` tools). Q-value credit assignment for agent learning.

### Current State

- **Phase A.1**: ✅ `blackboard_records` UNLOGGED table + ltree scope_path + TTL index created
- **Phase A.2**: ✅ `WriteBlackboard` / `ReadBlackboard` gRPC RPCs implemented
- **Phase A.3**: ✅ `blackboard_records` added to RLS policies
- **Phase A.4-A.6**: ⭕ TTL expiration + tool registration + tests remaining

### Full Plan

- [`brain/high_flat_memory_architecture.md`](./brain/high_flat_memory_architecture.md) — Full architecture
  - Phase A: Blackboard infrastructure ✅ (A.1-A.3 done, A.4-A.6 remaining)
  - Phase B: Experience memory & Q-values ⭕ (B.1-B.12)
  - Phase C: Compiler memory integration ⭕ (C.1-C.9)
  - Phase D: Synthesis workflow ("Sleep") ⭕ (D.1-D.12)
  - Phase E: Spatial query optimization ⭕ (E.1-E.7)
  - Phase F: Context Seeds ⭕ (F.1-F.4) — Deferred
  - Phase G: ContextView admin UI ⭕ (G.1-G.5)
  - Phase H: Field-level encryption (Shield) ⭕ (H.1-H.11)

### Related Plans

- [`brain/high_adaptive_agent_memory.md`](./brain/high_adaptive_agent_memory.md) — Phase 1-3 implementation details (Letta/Mem0/Hindsight patterns)
- [`brain/duckdb_analytical_engine.md`](./brain/duckdb_analytical_engine.md) — OLAP layer for cold memory analytics

---

## Phase 3: Worker & Sandboxes — 🚧 IN PROGRESS

**Priority**: HIGH
**Status**: Sandbox architecture defined; implementation pending

- [`worker/high_worker_sandboxes.md`](./worker/high_worker_sandboxes.md) — `ExecuteCode` sandbox (nsjail/bubblewrap) for safe code execution
- [`worker/high_project_migration_overlay.md`](./worker/high_project_migration_overlay.md) — Cross-version migration tooling

### Done

- [`worker/done/implementation.md`](./worker/done/implementation.md) — Core worker implementation ✅

---

## Phase 4: Commerce Extension — 🚧 PHASES 1-3 COMPLETE, PHASE 4 REMAINING

**Status**: Phases 1–3 ✅ COMPLETE; Phase 4 (Worker integration) remaining
**Priority**: HIGH

### Completed Work

- **Phase 1**: Multi-Graph Manifest Migration ✅
- **Phase 2**: Commerce Federated Tool Handlers ✅
- **Phase 3**: Cleanup commerce package (removed `contextunity-router`, `langgraph`, `langchain`) ✅
- **News Engine**: Removed from monorepo (Option B), content tools wired as platform tools ✅

### Related Plans

- [`_extensions/commerce/high_manifest_integration.md`](./_extensions/commerce/high_manifest_integration.md) — Phase 4 remaining: Worker workflows via manifest
- [`extensions/high_commerce_analytics_engine.md`](./extensions/high_commerce_analytics_engine.md) — Parquet archival, backup strategy, data migration (IN PROGRESS)
- [`extensions/high_harvester_connector_architecture.md`](./extensions/high_harvester_connector_architecture.md) — Architectural separation (PLANNING)
- [`_extensions/commerce/price_list_manager.md`](./_extensions/commerce/price_list_manager.md) — Price list management
- [`_extensions/commerce/product_creation_graph.md`](./_extensions/commerce/product_creation_graph.md) — Product creation workflow
- [`_extensions/commerce/lexicon-content-generation.md`](./_extensions/commerce/lexicon-content-generation.md) — Content generation
- [`_extensions/commerce/high_wiki_taxonomy_pim_crosslinks.md`](./_extensions/commerce/high_wiki_taxonomy_pim_crosslinks.md) — Taxonomy crosslinks

---

## Phase 5: Router Tool Binding + Auth Contract — 🚧 IMPLEMENTED, VERIFICATION PENDING

**Status**: Code implemented; tests passing (485 passed)
**Priority**: CRITICAL

- Router clean graph contract refactor complete
- Platform tool attenuation restored
- HMAC (open-source) vs Ed25519 (enterprise) token flows separated
- `RegisterManifest` scoped auth restored

### Remaining

- View dashboard auth route test requires Django settings in shell
- Final verification and cleanup

---

## Phase 6: Core Platform & Infrastructure Hardening

**Focus**: Deployment stability, testing, configuration pipelines. Can proceed in parallel.

### Planned

- [`_platform/high_systemd_deployment_architecture.md`](./_platform/high_systemd_deployment_architecture.md) — Unified 3-Tier Configuration, Idempotent Deploys
- [`_platform/mid_git_culture.md`](./_platform/mid_git_culture.md) — Git culture & conventions
- [`_platform/mid_ecosystem_integration_tests.md`](./_platform/mid_ecosystem_integration_tests.md) — Integration test suite
- [`_platform/high_service_mesh_tailscale.md`](./_platform/high_service_mesh_tailscale.md) — Service mesh with Tailscale
- [`_platform/high_gdpr_compliance_hardening.md`](./_platform/high_gdpr_compliance_hardening.md) — GDPR compliance

### Completed

- [`_platform/done/access_authorization_unification.plan.md`](./_platform/done/access_authorization_unification.plan.md) ✅
- [`_platform/done/audit_contextunit_conformance.md`](./_platform/done/audit_contextunit_conformance.md) ✅
- [`_platform/done/high_manifest_federated_execution.md`](./_platform/done/high_manifest_federated_execution.md) ✅
- [`_platform/done/high_public_upstream_sync.md`](./_platform/done/high_public_upstream_sync.md) ✅
- [`_platform/done/high_strix_security_report.md`](./_platform/done/high_strix_security_report.md) ✅
- [`_platform/done/medium_mtls_grpc.md`](./_platform/done/medium_mtls_grpc.md) ✅
- [`_platform/done/mid_grpc_ci_automation.md`](./_platform/done/mid_grpc_ci_automation.md) ✅
- [`_platform/done/security_asymmetric_isolation.plan.md`](./_platform/done/security_asymmetric_isolation.plan.md) ✅
- [`_platform/done/token-enforcement-plan.md`](./_platform/done/token-enforcement-plan.md) ✅
- [`_platform/done/unified_project_manifest.md`](./_platform/done/unified_project_manifest.md) ✅

---

## Phase 7: Independent Enhancement Tracks

Can be executed in parallel — no blocking dependencies.

### Router Enhancements (Independent)

- [`router/high_drop_langchain.md`](./router/high_drop_langchain.md) — Remove langchain-core, keep langgraph. **No blocking dependencies** — can ship anytime.
- [`router/high_search_data_source.md`](./router/high_search_data_source.md) — Search as a data source
- [`router/high_security_hardening.md`](./router/high_security_hardening.md) — Router security hardening
- [`router/high_tool_binding_auth_contract_cleanup.md`](./router/high_tool_binding_auth_contract_cleanup.md) — Auth contract cleanup

### Brain Enhancements

- [`brain/duckdb_analytical_engine.md`](./brain/duckdb_analytical_engine.md) — Embedded columnar analytics via DuckDB. Offloads OLAP from hot Postgres.
- [`brain/high_adaptive_agent_memory.md`](./brain/high_adaptive_agent_memory.md) — Implementation reference for Flat Memory phases

### RAG Extension

- [`_extensions/rag/high_agnostic_upload_pipeline.md`](./_extensions/rag/high_agnostic_upload_pipeline.md) — Agnostic upload pipeline
- [`_extensions/rag/high_dynamic_content_types.md`](./_extensions/rag/high_dynamic_content_types.md) — Dynamic content types
- [`extensions/rag/high_agui_security_hardening.md`](./extensions/rag/high_agui_security_hardening.md) — AGUI security hardening

---

## Phase 8: Security Hardening (Shield, Zero, View)

**Priority**: HIGH

### Shield (All Plans)

- [`shield/high_security_mitigation.md`](./shield/high_security_mitigation.md) — Core token, secret, and policy mitigations
- [`shield/high_rust_pyo3_performance_core.md`](./shield/high_rust_pyo3_performance_core.md) — Replacing bottlenecks with Rust extensions
- [`shield/high_secrets_vault_and_encryption.md`](./shield/high_secrets_vault_and_encryption.md) — Centralized secrets proxy
- [`shield/high_service_hardening.md`](./shield/high_service_hardening.md) — Shield service hardening
- [`shield/low_future_enterprise_rpcs.md`](./shield/low_future_enterprise_rpcs.md) — Future enterprise RPCs
- [`shield/low_on_premise_file_scanner.md`](./shield/low_on_premise_file_scanner.md) — On-premise file scanner

### Shield Done

- [`shield/done/core_shield_split.md`](./shield/done/core_shield_split.md) ✅
- [`shield/done/create_project_admin_shield.md`](./shield/done/create_project_admin_shield.md) ✅
- [`shield/done/high_enterprise_compliance_suite.md`](./shield/done/high_enterprise_compliance_suite.md) ✅
- [`shield/done/high_enterprise_security_controls.md`](./shield/done/high_enterprise_security_controls.md) ✅
- [`shield/done/high_kms_hsm_signing_rotation.md`](./shield/done/high_kms_hsm_signing_rotation.md) ✅
- [`shield/done/high_rag_chatbot_security_hardening.md`](./shield/done/high_rag_chatbot_security_hardening.md) ✅
- [`shield/done/high_rag_security_hardening.md`](./shield/done/high_rag_security_hardening.md) ✅
- [`shield/done/high_secrets_encryption_posture.md`](./shield/done/high_secrets_encryption_posture.md) ✅
- [`shield/done/high_secrets_vault_and_encryption.md`](./shield/done/high_secrets_vault_and_encryption.md) ✅
- [`shield/done/high_secrets_vault_phase1_env.md`](./shield/done/high_secrets_vault_phase1_env.md) ✅
- [`shield/done/mid_grpc_tls_implementation.md`](./shield/done/mid_grpc_tls_implementation.md) ✅
- [`shield/done/mid_grpc_tls_security.md`](./shield/done/mid_grpc_tls_security.md) ✅
- [`shield/done/security_mitigation_closed.md`](./shield/done/security_mitigation_closed.md) ✅

### Zero (All Plans)

- [`zero/high_security_mitigation.md`](./zero/high_security_mitigation.md) — Data masking and privacy
- [`zero/high_zero_trust_egress_proxy.md`](./zero/high_zero_trust_egress_proxy.md) — Agent egress isolation

### Zero Done

- [`zero/done/high_pii_masking_gateway.md`](./zero/done/high_pii_masking_gateway.md) ✅
- [`zero/done/high_privacy_proxy_persona_engine.md`](./zero/done/high_privacy_proxy_persona_engine.md) ✅
- [`zero/done/mid_echo_framework_capabilities.md`](./zero/done/mid_echo_framework_capabilities.md) ✅
- [`zero/done/permission_scopes_audit.md`](./zero/done/permission_scopes_audit.md) ✅

### View

- [`view/high_view_security_mitigation.md`](./view/high_view_security_mitigation.md) — Dashboard authentication
- [`view/high_mcp_security_hardening.md`](./view/high_mcp_security_hardening.md) — MCP server security
- [`view/mid_agent_profile_management.md`](./view/mid_agent_profile_management.md) — Agent profile management

### View Done

- [`view/done/gap2_admin_client_auth.md`](./view/done/gap2_admin_client_auth.md) ✅

### Platform Security

- [`_platform/high_postgres_production_hardening.md`](./_platform/high_postgres_production_hardening.md)
- [`_platform/high_platform_security_and_licensing.md`](./_platform/high_platform_security_and_licensing.md)
- [`_platform/high_test_suite_budget_architecture.md`](./_platform/high_test_suite_budget_architecture.md)

---

## Phase 9: Deferred (Blocked by Brain Flat Memory)

These require working Flat Memory before they can start.

- [`router/high_autonomous_graph_generation.md`](./router/high_autonomous_graph_generation.md) — Self-evolving agents. **Blocked by**: Brain Flat Memory Phase B
- [`router/high_autonomous_model_distillation.md`](./router/high_autonomous_model_distillation.md) — Teacher-Student LoRA pipeline. **Blocked by**: Flat Memory Phase B (Q-values as training signal)

---

## Phase 10: Developer Experience, View & Tooling

### View & Dashboard

- [`view/high_autonomous_control_panel.md`](./view/high_autonomous_control_panel.md) — Control panel
- [`view/high_enterprise_analytics_platform.md`](./view/high_enterprise_analytics_platform.md) — Enterprise analytics
- [`view/mid_agent_profile_management.md`](./view/mid_agent_profile_management.md) — Agent profiles

### Workshop & Tooling

- [`workshop/high_contextdocs_mcp_server.md`](./workshop/high_contextdocs_mcp_server.md) — ContextDocs MCP server
- [`workshop/high_pipeline_factory_and_compiler.md`](./workshop/high_pipeline_factory_and_compiler.md) — Pipeline factory
- [`workshop/high_project_registration_and_sync.md`](./workshop/high_project_registration_and_sync.md) — Project registration
- [`workshop/high_rag_settings_evaluation_framework.md`](./workshop/high_rag_settings_evaluation_framework.md) — RAG evaluation

### Platform DX

- [`_platform/unified_cli.md`](./_platform/unified_cli.md) — Unified CLI (`contextunity`)
- [`_platform/mid_local_execution_mode.md`](./_platform/mid_local_execution_mode.md) — Local execution mode
- [`_platform/mid_sqlite_vec_local_dev.md`](./_platform/mid_sqlite_vec_local_dev.md) — SQLite-vec for local dev
- [`_platform/mid_graceful_degradation.md`](./_platform/mid_graceful_degradation.md) — Graceful degradation
- [`_platform/mid_deployment_orchestration.md`](./_platform/mid_deployment_orchestration.md) — Deployment orchestration

---

## Phase 11: Future Domains & Extended Capabilities

### Spatial

- [`spatial/concept_geospatial_intelligence.md`](./spatial/concept_geospatial_intelligence.md) — Geospatial intelligence
- [`spatial/high_google_voice_personal_assistant.md`](./spatial/high_google_voice_personal_assistant.md) — Google voice assistant
- [`spatial/high_voice_ai_livekit_telephony.md`](./spatial/high_voice_ai_livekit_telephony.md) — Voice AI / LiveKit telephony
- [`spatial/mid_spatial_indexing.md`](./spatial/mid_spatial_indexing.md) — Spatial indexing

### Commerce Extensions

- [`_extensions/commerce/price_list_manager.md`](./_extensions/commerce/price_list_manager.md) — Price list management
- [`_extensions/commerce/product_creation_graph.md`](./_extensions/commerce/product_creation_graph.md) — Product creation graph
- [`_extensions/commerce/lexicon-content-generation.md`](./_extensions/commerce/lexicon-content-generation.md) — Content generation
- [`_extensions/commerce/high_wiki_taxonomy_pim_crosslinks.md`](./_extensions/commerce/high_wiki_taxonomy_pim_crosslinks.md) — Wiki taxonomy crosslinks
- [`extensions/med_commerce_demand_intelligence.md`](./extensions/med_commerce_demand_intelligence.md) — Demand intelligence

### Platform Future

- [`_platform/low_openfang_a2a_bridge.md`](./_platform/low_openfang_a2a_bridge.md) — OpenFang A2A Bridge

---

## Completed Plans Summary

### Brain Done (11 plans)
- agent_memory_system.md, graph-search-rpc.md, grpc_integration_fixes.md, high_migration_rag_ingest_router_to_brain.md, high_postgres_cognee_transition.md, high_postgres_pgvector_knowledge_store.md, high_postgres_rerank_analysis.md, implementation_order.md, knowledge_architecture.md, mid_vertex_rag_deployment.md, redis-semantic-cache-and-nlp-enrichment.md

### Router Done (27 plans)
- dispatcher_agent_implementation.md, dispatcher_security_improvements.md, gap3_permission_interceptor.md, gardener_architecture.md, high_contextrouter_rag_security.md, high_enterprise_first_architecture.md, high_federated_edge_deployment.md, high_federated_tools_v2.md, high_gardener_brain_grpc_migration.md, high_graph_compiler.md, high_integration_boundaries_extensibility.md, high_memory_cache_transition.md, high_observability_provenance_tracing.md, high_pro_postgres_memory_suite.md, high_pydantic_ai_patterns_adoption.md, high_secure_tool_enforcement.md, high_security_mitigation.md, high_unified_memory_architecture.md, high_websocket_architecture.md, high_yaml_plugins_migration.md, implementation_order.md, low_gcs_fuse_assets.md, mid_manifest_graph_selection.md, mid_multi_instance_safe_state.md, mid_shield_zero_integration.md, retrieval_architecture.md, secure_dispatcher_analysis.md, shield_zero_integration_gap.md, trace_handling_architecture.md

### Shield Done (15 plans)
- core_shield_split.md, create_project_admin_shield.md, high_enterprise_compliance_suite.md, high_enterprise_security_controls.md, high_kms_hsm_signing_rotation.md, high_rag_chatbot_security_hardening.md, high_rag_security_hardening.md, high_secrets_encryption_posture.md, high_secrets_vault_and_encryption.md, high_secrets_vault_phase1_env.md, mid_grpc_tls_implementation.md, mid_grpc_tls_security.md, security_mitigation_closed.md

### Commerce Done (4 plans)
- frontend_client_agents.md, full_dealer_management.md, product_class.md, service_agnostic_roadmap.md

### Platform Done (11 plans)
- access_authorization_unification.plan.md, audit_contextunit_conformance.md, high_manifest_federated_execution.md, high_public_upstream_sync.md, high_strix_security_report.md, medium_mtls_grpc.md, mid_grpc_ci_automation.md, security_asymmetric_isolation.plan.md, token-enforcement-plan.md, unified_project_manifest.md

### Zero Done (4 plans)
- high_pii_masking_gateway.md, high_privacy_proxy_persona_engine.md, mid_echo_framework_capabilities.md, permission_scopes_audit.md

### View Done (1 plan)
- gap2_admin_client_auth.md

### Worker Done (1 plan)
- implementation.md

### News Done (1 plan)
- high_manifest_integration.md (Option B — removed from monorepo)