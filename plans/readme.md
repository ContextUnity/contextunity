# ContextUnity Plans — Active Inventory

> **Updated**: 2026-02-13  
> **Total active plans**: 31 (reduced from 71 after consolidation + archival)

---

## Summary by Domain

### 🧠 Brain (1 active plan)

| File | Lines | Summary |
|------|-------|---------|
| **`brain/agent_memory_system.md`** | 810 | **Master plan.** Consolidated from 6 prior plans. Covers 5-layer memory architecture (Semantic/Episodic/Entity/Procedural/Working), BrainClient SDK gaps, schema fixes (`user_facts.tenant_id`), Redis migration to Brain, `agent_traces` table, memory tools for agents, Cognee KG role, reranking architecture, retention/distillation. |

**Archived**: `grpc_integration_fixes.md`, `implementation_order.md`, `knowledge_architecture.md` — all superseded by working code + memory system plan.

### 🔀 Router (9 active plans)

| File | Lines | Summary |
|------|-------|---------|
| `router/retrieval_architecture.md` | 49 | RAG pipeline overview: Brain backend, graph expansion, reranking, tool system |
| `router/gardener_architecture.md` | 216 | Gardener enrichment: hybrid LLM+deterministic taxonomy enrichment |
| `router/high_plugin_architecture.md` | 204 | Plugin system: YAML-described bundles of graphs+agents+tools+connectors |
| `router/high_observability_provenance_tracing.md` | 101 | End-to-end tracing contract: trace_id propagation, Langfuse+OTel, redaction |
| `router/high_rag_settings_evaluation_framework.md` | 295 | Config sweep + LLM judging for RAG settings optimization |
| `router/cli_backends_integration.md` | 1718 | CLI agents (codex-cli, openagent) as Dispatcher tools |
| `router/high_google_voice_personal_assistant.md` | 109 | Voice engine + Personal RAG from Postgres KG |
| `router/mid_multi_instance_scaling.md` | 397 | Horizontal scaling: stateless Router + shared state strategies |
| `router/secure_dispatcher_analysis.md` | 373 | Security analysis: Dispatcher hardening recommendations |
| `router/implementation_order.md` | 69 | Phase tracker for Router milestones |

### 🛡️ Shield (6 active plans)

| File | Lines | Summary |
|------|-------|---------|
| `shield/core_shield_split.md` | 131 | Public Core vs Pro Shield security tier separation |
| `shield/high_enterprise_compliance_suite.md` | 264 | SOC2/HIPAA/GDPR compliance framework |
| `shield/high_enterprise_security_controls.md` | 76 | KMS, Secret Manager, network perimeters |
| `shield/high_kms_hsm_signing_rotation.md` | 98 | HSM-backed signing + key rotation |
| `shield/high_rag_chatbot_security_hardening.md` | 267 | Prompt injection, RAG isolation, monitoring |
| `shield/high_rust_pyo3_performance_core.md` | 174 | Rust/PyO3 for performance-critical Shield ops |
| `shield/high_secrets_encryption_posture.md` | 102 | Secrets management + encryption at rest |

### 📦 Core (2 active plans)

| File | Lines | Summary |
|------|-------|---------|
| `core/implementation.md` | 24 | ContextCore shared infrastructure overview |
| `core/mid_health_checks_kubernetes.md` | 17 | K8s health check gRPC endpoints |

### 🛒 Commerce (1 active plan)

| File | Lines | Summary |
|------|-------|---------|
| `commerce/service_agnostic_roadmap.md` | 35 | Project-agnostic Commerce service roadmap |

### 🌐 Net (empty — all archived)

All 9 `net/` stub plans (15-18 lines each, objectives-only) archived.

### 📊 Studio (1 active plan)

| File | Lines | Summary |
|------|-------|---------|
| `studio/high_enterprise_analytics_platform.md` | 334 | Enterprise analytics dashboards |

### 🔊 Spatial (2 active plans)

| File | Lines | Summary |
|------|-------|---------|
| `spatial/high_audio_pipeline_stt_tts.md` | 16 | Audio STT/TTS pipeline |
| `spatial/mid_spatial_indexing.md` | 14 | 3D spatial indexing |

### 🥷 Zero (1 active plan)

| File | Lines | Summary |
|------|-------|---------|
| `zero/high_privacy_proxy_persona_engine.md` | 64 | Privacy proxy + persona engine |

### 📋 Cross-cutting (6 active plans)

| File | Lines | Summary |
|------|-------|---------|
| `execution_master_plan.md` | 64 | Overall execution timeline |
| `context_unity.md` | 39 | Planning principles |
| `integration/contract_audit_report.md` | 110 | Cross-service contract audit |
| `migration_parity_audit.md` | 49 | cu→contextunity migration parity |
| `migration_source_target_mapping.md` | 60 | Migration source→target file map |
| `documentation_alignment_matrix.md` | 36 | Doc sites alignment tracker |

---

## Architecture: How Plans Map to ContextUnity Services

```
┌─────────────────────────────────────────────────────────────────┐
│                   ContextUnity Service Mesh                      │
│                                                                  │
│  ┌─────────────────┐     ┌─────────────────┐                    │
│  │  Router (Mind)   │────▶│  Brain (Memory)  │                    │
│  │  • RAG pipeline  │     │  • Postgres+pgvec│                    │
│  │  • Agent graphs  │     │  • Cognee KG     │                    │
│  │  • Reranking     │     │  • Agent memory  │                    │
│  │  • Dispatcher    │     │  • Redis cache   │                    │
│  └────────┬────────┘     └─────────────────┘                    │
│           │                                                      │
│  ┌────────▼────────┐     ┌─────────────────┐                    │
│  │  Worker (Hands)  │     │  Commerce (PIM)  │                    │
│  │  • Temporal jobs │     │  • Harvester     │                    │
│  │  • Schedules     │     │  • Gardener      │                    │
│  └─────────────────┘     └─────────────────┘                    │
│                                                                  │
│  ┌─────────────────┐     ┌─────────────────┐                    │
│  │  Shield (Guard)  │     │   Zero (Privacy) │                    │
│  │  • Token system  │     │  • PII masking   │                    │
│  │  • Compliance    │     │  • Persona engine│                    │
│  └─────────────────┘     └─────────────────┘                    │
│                                                                  │
│  ┌─────────────────┐     ┌─────────────────┐                    │
│  │  Core (Kernel)   │     │   View (Admin)   │                    │
│  │  • ContextUnit   │     │  • Admin UI      │                    │
│  │  • SDK/Protos    │     │  • Dashboard     │                    │
│  └─────────────────┘     └─────────────────┘                    │
└─────────────────────────────────────────────────────────────────┘
```

### Key Architecture Decisions (from plans)

1. **Reranking**: Router-side pipeline step, NOT a tool or Brain operation. Brain returns raw candidates → Router applies MMR + cross-encoder rerank → trims to `final_k`. Config: `RERANKING_ENABLED`.

2. **Cognee**: Brain-owned KG extraction at ingestion time. Populates `knowledge_edges`. Router queries the graph at retrieval time via `Brain.graph_search()`. Not exposed as agent tool.

3. **Dispatcher Agent**: Universal always-active agent with tool access. Routes user intent to specialized graphs (RAG, Commerce, PinkPony). Memory tools auto-discovered via `discover_all_tools()`.

4. **Custom Graphs**: Each project defines its own graphs in `cu-projects/{name}/`. Graphs use `BrainClient` SDK for domain data. Memory tools are graph-agnostic — any graph gets them.

5. **Redis**: Currently orphaned in Router. Plan: migrate to Brain as cache tier. Keys namespaced by `{layer}:{tenant}:{scope}:{key}`.

---

## Archive

`plans/archive/` contains 30+ historical plans that have been completed, superseded, or consolidated.
These are preserved as architectural reference but should NOT be used for implementation.