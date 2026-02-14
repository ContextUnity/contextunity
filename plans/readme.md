# ContextUnity Plans — Active Inventory

> **Updated**: 2026-02-14  
> **Total active plans**: 15 (reduced from 31 after DOD completion + archival)

---

## Summary by Domain

### 🧠 Brain (1 active plan)

| File | Lines | Summary |
|------|-------|---------|
| **`brain/agent_memory_system.md`** | 810 | **Master plan.** 5-layer memory, BrainClient SDK, retention pipeline, Cognee KG, reranking. Sprint 5.1 retention done. LLM distillation deferred. |

### 🔀 Router (6 active plans)

| File | Lines | Summary |
|------|-------|---------|
| `router/gardener_architecture.md` | 216 | Gardener enrichment: hybrid LLM+deterministic taxonomy |
| `router/high_plugin_architecture.md` | 204 | Plugin system: YAML-described bundles |
| `router/high_google_voice_personal_assistant.md` | 109 | Voice engine + Personal RAG |
| `router/high_rag_settings_evaluation_framework.md` | 295 | Config sweep + LLM judging for RAG |
| `router/mid_multi_instance_scaling.md` | 397 | Horizontal scaling strategies |
| `router/cli_backends_integration.md` | 1718 | CLI agents as Dispatcher tools |

**Done** (moved to `router/done/`): implementation_order, secure_dispatcher_analysis, trace_handling_architecture, retrieval_architecture, high_observability_provenance_tracing

### 🛡️ Shield (1 active plan)

| File | Lines | Summary |
|------|-------|---------|
| `shield/high_rust_pyo3_performance_core.md` | 174 | Rust/PyO3 for performance-critical Shield ops |

**Done** (moved to `shield/done/`): core_shield_split, compliance_suite, enterprise_security, kms_hsm, rag_chatbot_hardening, secrets_encryption

### 📦 Core (1 active plan)

| File | Lines | Summary |
|------|-------|---------|
| `core/mid_health_checks_kubernetes.md` | 17 | K8s health check gRPC endpoints |

**Done** (moved to `core/done/`): access_control_architecture (DOD 30/30), implementation

### 🛒 Commerce (1 active plan)

| File | Lines | Summary |
|------|-------|---------|
| `commerce/service_agnostic_roadmap.md` | 35 | Project-agnostic Commerce roadmap |

### 🌐 Net (0 active plans)

All 10 net stubs were archived as unexecuted placeholders to `plans/archive/net/`.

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
| `zero/high_privacy_proxy_persona_engine.md` | 65 | Privacy proxy (95% — remaining: deanonymize scope, voice) |

### 📋 Cross-cutting (1 active plan)

| File | Lines | Summary |
|------|-------|---------|
| `documentation_alignment_matrix.md` | 36 | Doc sites alignment tracker |

**Done** (moved to `done/`): execution_master_plan, implementation_roadmap, contract_audit_report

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

---

## Archive

`plans/archive/` contains 30+ historical plans that have been completed, superseded, or consolidated.
`plans/archive/net/` contains 10 unexecuted networking stubs (objectives-only, never implemented).
`plans/<service>/done/` contains completed plans per service.
`plans/done/` contains completed cross-cutting plans.
These are preserved as architectural reference but should NOT be used for implementation.