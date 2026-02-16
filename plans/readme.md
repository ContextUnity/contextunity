# ContextUnity Plans — Active Inventory

> **Updated**: 2026-02-14
> **Total active plans**: 12

---

## Summary by Domain

### 🧠 Brain (0 active plans)

All plans completed. See `brain/done/` (9 plans including agent_memory_system).

### 🔀 Router (3 active plans)

| File | Lines | Summary |
|------|-------|---------|
| `router/high_plugin_architecture.md` | 186 | Plugin system: manifest, capability isolation (~60% implemented) |
| `router/high_rag_settings_evaluation_framework.md` | 297 | Config sweep + LLM judging for RAG settings |
| `router/cli_backends_integration.md` | 1718 | CLI agents as Dispatcher tools (0% implemented, large spec) |

**Done** (moved to `router/done/`): gardener_architecture, dispatcher_agent_implementation, dispatcher_security_improvements, implementation_order, secure_dispatcher_analysis, trace_handling_architecture, retrieval_architecture, high_observability_provenance_tracing, mid_multi_instance_scaling (obsolete), mid_multi_instance_safe_state

### 🛡️ Shield (1 active plan)

| File | Lines | Summary |
|------|-------|---------|
| `shield/high_rust_pyo3_performance_core.md` | 174 | Rust/PyO3 for performance-critical Shield ops |

**Done** (moved to `shield/done/`): core_shield_split, compliance_suite, enterprise_security, kms_hsm, rag_chatbot_hardening, secrets_encryption

### 📦 Core (0 active plans)

All plans completed. See `core/done/`.

**Done**: access_control_architecture (DOD 30/30), contextunit_unification, implementation, contract_audit_report, execution_master_plan, implementation_roadmap, migration_parity_audit, migration_source_target_mapping, testing_strategy

### 🛒 Commerce (0 active plans)

All plans completed. See `commerce/done/`.

**Done**: frontend_client_agents, full_dealer_management, product_class, service_agnostic_roadmap

### 🥷 Zero (0 active plans)

All plans completed. See `zero/done/`.

**Done**: high_pii_masking_gateway, high_privacy_proxy_persona_engine, mid_echo_framework_capabilities, permission_scopes_audit

### 🔊 Spatial (2 active plans)

| File | Lines | Summary |
|------|-------|---------|
| `spatial/high_google_voice_personal_assistant.md` | 110 | Voice STT/TTS + personal RAG assistant (Google provider) |
| `spatial/mid_spatial_indexing.md` | 14 | 3D spatial indexing (stub) |

### 🌐 Unity — Cross-cutting (6 active plans)

| File | Lines | Summary |
|------|-------|---------|
| `unity/high_contextdocs_mcp_server.md` | 290 | Workshop MCP: semantic doc search (Brain vectors), smart ingestion with quality gates, staleness detection, devtools (ruff/pytest) — lives in contextworkshop |
| `unity/high_deployment_orchestration.md` | 560 | Auto-registration, parallel instances, load balancing, state persistence, Temporal DB config, multi-tier memory vs Redis for AI, deploy targets (LXC/K8s/cloud) |
| `unity/high_idempotent_deploy_lxc_vps.md` | 430 | Ansible + Pulumi for idempotent LXC/VPS deploy: systemd units, roles, secrets vault, provisioning |
| `unity/mid_health_checks_kubernetes.md` | 280 | gRPC health checks, Django healthz, graceful shutdown, Docker/K8s probes |
| `unity/high_enterprise_analytics_platform.md` | 335 | Enterprise analytics dashboards, usage patterns, BI |
| `unity/high_postgres_production_hardening.md` | 50 | Postgres tuning (8GB RAM), WAL archiving (PITR), logical backups (pgbackrest/pg_dump) |
| `documentation_alignment_matrix.md` | 38 | Doc sites alignment tracker |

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
│  │  Core (Kernel)   │     │  Spatial (3D/AV) │                    │
│  │  • ContextUnit   │     │  • Voice I/O     │                    │
│  │  • SDK/Protos    │     │  • 3D indexing   │                    │
│  └─────────────────┘     └─────────────────┘                    │
└─────────────────────────────────────────────────────────────────┘
```

---

## Archive

`plans/archive/` contains 30+ historical plans that have been completed, superseded, or consolidated.
`plans/archive/net/` contains 10 unexecuted networking stubs (objectives-only, never implemented).
`plans/<service>/done/` contains completed plans per service.
These are preserved as architectural reference but should NOT be used for implementation.