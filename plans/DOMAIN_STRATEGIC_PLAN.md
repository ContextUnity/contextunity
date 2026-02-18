# ContextUnity: Domain Strategic Plan

> **Created**: 2026-02-18
> **Updated**: 2026-02-18
> **Author**: AI-OS Architecture Team

---

## Vision

ContextUnity evolves from an Enterprise AI Framework (collection of microservices)
into an **AI Operating System (AI-OS)** — a programmable platform that:

1. **Controls** — Always-on dispatcher with "Safe God-Mode" (sandbox execution + HITL approval)
2. **Protects** — AOT-compiled binaries + Ed25519 license signing + pentest-verified security
3. **Builds** — Pipeline Factory that compiles YAML → working code → deployed infrastructure
4. **Speaks** — Voice-AI via LiveKit telephony with zero-platform-overhead streaming
5. **Sells** — Three-tier commercial model (Лопата / Оренда / Завод)

---

## Transport Domain: `contextrouter.net`

All inter-service and external communication flows through the unified transport domain:

| Endpoint | Protocol | Purpose |
|----------|----------|---------|
| `grpc.contextrouter.net:50051` | gRPC (H2) | Service-to-service: Brain, Worker, Shield, projects |
| `api.contextrouter.net/v1` | REST/HTTPS | External API, SaaS tenants, webhooks, admin |
| `ws.contextrouter.net` | WebSocket (WSS) | Real-time: chat, voice sessions, HITL approvals |

### Service Auto-Discovery

Every service and project discovers Router via environment:

```bash
# Core services (.env)
CONTEXTROUTER_GRPC_URL=grpc.contextrouter.net:50051

# Projects (NSZU, Traverse, etc.)
CONTEXTROUTER_GRPC_URL=grpc.contextrouter.net:50051
CONTEXT_TENANT_ID=nszu
CONTEXT_API_KEY=ctx_nszu_...

# Browser / SaaS clients
API_BASE_URL=https://api.contextrouter.net/v1
WS_URL=wss://ws.contextrouter.net
```

---

## Service Mesh

```
            ┌──────────────────────────────────────────────────────────────┐
            │                    ContextUnity Platform                      │
            │                                                               │
            │   ContextCore (Kernel)                                        │
            │   ├── ContextUnit Protocol (envelope for ALL data)            │
            │   ├── ContextToken Auth (Ed25519 signed)                      │
            │   ├── gRPC Contracts (.proto)                                 │
            │   └── Shared SDK + Config (pydantic)                          │
            │                                                               │
            │        grpc.contextrouter.net:50051                           │
            │        api.contextrouter.net/v1                               │
            │        ws.contextrouter.net                                   │
            │                                                               │
            │   ┌─────────┐   ┌─────────┐   ┌─────────┐                   │
            │   │  Router  │   │  Brain   │   │  Worker  │                   │
            │   │  (Mind)  │   │ (Memory) │   │ (Hands)  │                   │
            │   │ LangGraph│   │ RAG+Vec  │   │ Temporal │                   │
            │   │ Dispatch │   │ KG+NLP   │   │ Sandbox  │                   │
            │   └────┬─────┘   └────┬─────┘   └────┬─────┘                   │
            │        │              │               │                        │
            │   ┌────┴─────┐  ┌────┴──────┐  ┌────┴──────┐                 │
            │   │  Shield  │  │   Zero    │  │ Commerce  │                 │
            │   │ (Bouncer)│  │ (Privacy) │  │  (PIM)    │                 │
            │   │ Auth+Enc │  │ PII Mask  │  │ Harvest   │                 │
            │   │ HITL     │  │ Proxy     │  │ Lexicon   │                 │
            │   └──────────┘  └──────────┘  └──────────┘                  │
            │                                                               │
            │   ┌──────────┐  ┌──────────┐  ┌──────────┐                  │
            │   │  View    │  │ Workshop │  │ Spatial  │                   │
            │   │ (Admin)  │  │ (DevOps) │  │ (Geo+    │                   │
            │   │ Dashboard│  │ Pipeline │  │  Voice)  │                   │
            │   │ Django   │  │ Compiler │  │ LiveKit  │                   │
            │   └──────────┘  └──────────┘  └──────────┘                  │
            │                                                               │
            │   ┌─────────────────────────────────────┐                    │
            │   │            Projects                   │                    │
            │   │  NSZU (Healthcare) │ Traverse (E-com) │                    │
            │   │  Pink Pony (News)  │ Command-PM (PM)  │                    │
            │   └─────────────────────────────────────┘                    │
            └──────────────────────────────────────────────────────────────┘
```

---

## Plans Index

### 🧠 ContextRouter — The Mind (`router/`)

| # | Plan | Priority | Status | Description |
|---|------|----------|--------|-------------|
| 1 | [Runtime Dispatcher & Sandboxes](router/high_runtime_dispatcher_and_sandboxes.md) | 🔴 HIGH | 📋 Plan | Always-on dispatcher, ephemeral sandboxes (Docker), ToolRisk HITL, persistent Redis sessions, multi-trigger (Telegram/WS/REST/cron) |
| 2 | [CLI Backends Integration](router/cli_backends_integration.md) | 🔴 HIGH | 📋 Plan | Agnostic model provider abstraction (OpenAI/Anthropic/Gemini/local) |
| 3 | [Plugin Architecture](router/high_plugin_architecture.md) | 🔴 HIGH | 📋 Plan | Plugin manifest, isolation, lifecycle, external graph registration |
| 4 | [RAG Settings Evaluation](router/high_rag_settings_evaluation_framework.md) | 🔴 HIGH | 📋 Plan | RAG quality evaluation and parameter tuning framework |
| 5 | [REST Gateway & Persistence](router/rest-gateway-project-persistence.md) | 🔴 HIGH | 📋 Plan | REST API gateway at `api.contextrouter.net/v1` with project persistence |
| — | [22 completed plans](router/done/) | — | ✅ Done | Dispatcher impl, security, WebSocket, Gardener, PydanticAI, observability... |

### 🏗️ ContextBrain — The Memory (`brain/`)

| # | Plan | Priority | Status | Description |
|---|------|----------|--------|-------------|
| 1 | [GraphSearch RPC](brain/graph-search-rpc.md) | 🟡 MED | ⏳ Phase 3 | Graph traversal RPC — Phase 1-2 done, Phase 3 (Router wiring) pending |
| 2 | [Redis Cache + NLP Enrichment](brain/redis-semantic-cache-and-nlp-enrichment.md) | 🟡 MED | ✅ Done | Embedding cache + spaCy NER + KeyBERT topics — all phases complete |
| — | [9 completed plans](brain/done/) | — | ✅ Done | Postgres KG, pgvector, Cognee, RAG migration, reranking... |

### 🔒 ContextShield — The Bouncer (`shield/`)

| # | Plan | Priority | Status | Description |
|---|------|----------|--------|-------------|
| 1 | [Secrets Vault & Encryption](shield/high_secrets_vault_and_encryption.md) | 🔴 HIGH | 📋 Plan | Unified secrets management, pluggable backends (PG→Vault→Cloud), key rotation |
| 2 | [Rust+PyO3 Performance Core](shield/high_rust_pyo3_performance_core.md) | 🔴 HIGH | 📋 Plan | Rust-based crypto acceleration for high-throughput token verification |
| 3 | [gRPC TLS Implementation](shield/mid_grpc_tls_implementation.md) | 🟡 MED | 📋 Plan | Mutual TLS for inter-service gRPC communication |
| — | [8 completed plans](shield/done/) | — | ✅ Done | Core/Shield split, compliance, KMS/HSM, security hardening... |

### 🛡️ ContextZero — The Privacy Gate (`zero/`)

| # | Plan | Priority | Status | Description |
|---|------|----------|--------|-------------|
| — | [4 completed plans](zero/done/) | — | ✅ Done | PII masking gateway, privacy proxy, Echo framework, permission scopes |

### 🛒 ContextCommerce — The PIM (`commerce/`)

| # | Plan | Priority | Status | Description |
|---|------|----------|--------|-------------|
| 1 | [Lexicon Content Generation](commerce/lexicon-content-generation.md) | 🟡 MED | ⏳ Phase 1 | AI-generated product content (SEO, descriptions) — Phase 1 done |
| — | [4 completed plans](commerce/done/) | — | ✅ Done | Product class, dealer management, frontend agents, roadmap |

### 🌍 ContextSpatial — Geo + Voice (`spatial/`)

| # | Plan | Priority | Status | Description |
|---|------|----------|--------|-------------|
| 1 | [🎤 Voice-AI LiveKit Telephony](spatial/high_voice_ai_livekit_telephony.md) | 🔴 HIGH | 📋 Plan | LiveKit Agent adapter → OpenAI Realtime → gRPC bridge to Router/Brain/Shield. Browser + phone (SIP trunk). Demo in 1 evening. |
| 2 | [Geospatial Intelligence](spatial/concept_geospatial_intelligence.md) | 🟡 MED | 💭 Concept | PostGIS-based geo service, entity CRUD, spatial queries |
| 3 | [Spatial Indexing & 3D](spatial/mid_spatial_indexing.md) | 🟢 LOW | 💭 Concept | Force-directed graph → 3D coordinates for VR/AR |
| 4 | [Google Voice Assistant](spatial/high_google_voice_personal_assistant.md) | — | 🔀 Superseded | Replaced by LiveKit approach (#1) |

### 🏭 ContextWorkshop — The DevOps Factory (`workshop/`)

| # | Plan | Priority | Status | Description |
|---|------|----------|--------|-------------|
| 1 | [Pipeline Factory & Compiler](workshop/high_pipeline_factory_and_compiler.md) | 🔴 HIGH | 📋 Plan | DSL → AI-Compiler → Temporal deployment. CLI-first (YAML before UI). |

### 📊 ContextView — The Dashboard (`view/`)

| # | Plan | Priority | Status | Description |
|---|------|----------|--------|-------------|
| 1 | [Autonomous Control Panel](view/high_autonomous_control_panel.md) | 🔴 HIGH | 📋 Plan | Read-Write dashboard: HITL Inbox (approve/deny agent actions), Retry Trace (rerun from failure), Jobs Panel (trigger Worker workflows), Multi-Tenant Security (ContextToken `allowed_tenants` enforcement at Brain SQL level) |

### ⚙️ ContextCore — The Kernel (`core/`)

| # | Plan | Priority | Status | Description |
|---|------|----------|--------|-------------|
| — | [9 completed plans](core/done/) | — | ✅ Done | ContextUnit unification, access control, contract audit, testing... |

### 🔗 Cross-Platform (`unity/`)

| # | Plan | Priority | Status | Description |
|---|------|----------|--------|-------------|
| 1 | [Platform Security & Licensing](unity/high_platform_security_and_licensing.md) | 🔴 HIGH | 📋 Plan | AOT compilation (Nuitka), Ed25519 license signing, pentest strategy |
| 2 | [Federated Tool Execution](unity/high_federated_tool_execution.md) | 🔴 HIGH | ⏳ Phase 1 ✅ | BiDi Binding — Router as Cognition Provider, projects execute tools locally. Stream-only SQL, Temporal fallback, Enterprise on-premise |
| 3 | [Deployment Orchestration](unity/high_deployment_orchestration.md) | 🔴 HIGH | 📋 Plan | Ansible-based deployment for all services |
| 4 | [Idempotent Deploy LXC/VPS](unity/high_idempotent_deploy_lxc_vps.md) | 🔴 HIGH | 📋 Plan | LXC container deployment strategy |
| 5 | [ContextDocs MCP Server](unity/high_contextdocs_mcp_server.md) | 🔴 HIGH | 📋 Plan | MCP-based documentation and dev tool server |
| 6 | [Enterprise Analytics](unity/high_enterprise_analytics_platform.md) | 🔴 HIGH | 📋 Plan | Analytics and observability platform |
| 7 | [PostgreSQL Hardening](unity/high_postgres_production_hardening.md) | 🔴 HIGH | 📋 Plan | Database hardening for production |
| 8 | [Public Upstream Sync](unity/high_public_upstream_sync.md) | 🔴 HIGH | 📋 Plan | Open-source sync strategy |
| 9 | [Health Checks & K8s](unity/mid_health_checks_kubernetes.md) | 🟡 MED | 📋 Plan | Kubernetes readiness, liveness probes |
| 10 | [ContextUnit Conformance](unity/audit_contextunit_conformance.md) | 🟡 MED | 📋 Plan | Cross-service protocol compliance audit |

### 🔑 Cross-Cutting (root)

| # | Plan | Priority | Status | Description |
|---|------|----------|--------|-------------|
| 1 | [Token Enforcement](token-enforcement-plan.md) | 🔴 HIGH | 📋 Plan | ContextToken verification across all services |
| 2 | [Service Mesh Plan](service-mesh-plan.md) | 🔴 HIGH | 📋 Plan | gRPC service mesh topology and discovery |

---

## Execution Priority (Recommended Order)

### Sprint 1: Security Foundation (Week 1-2)
1. `shield/high_secrets_vault_and_encryption.md` — Phase 1-2 (Secrets + Encryption)
2. `unity/high_platform_security_and_licensing.md` — Phase 1 (License Infrastructure)
3. `token-enforcement-plan.md` — Token verification in all services
4. `shield/mid_grpc_tls_implementation.md` — mTLS between services

### Sprint 2: Dispatcher Power (Week 3-4)
5. `router/high_runtime_dispatcher_and_sandboxes.md` — Phase 1-2 (Sandbox + Tools)
6. `router/high_plugin_architecture.md` — Phase 1 (Plugin Manifest)
7. `router/rest-gateway-project-persistence.md` — REST API at `api.contextrouter.net/v1`

### Sprint 3: Voice + Commercial (Week 5-6)
8. `spatial/high_voice_ai_livekit_telephony.md` — Phase 1-3 (LiveKit Agent + gRPC bridge + browser)
9. `unity/high_platform_security_and_licensing.md` — Phase 2-3 (AOT + Pentest)
10. `workshop/high_pipeline_factory_and_compiler.md` — Phase 1-2 (DSL + Templates)

### Sprint 4: Platform Maturity (Week 7-8)
11. `router/high_runtime_dispatcher_and_sandboxes.md` — Phase 3-5 (HITL + Session + Triggers)
12. `workshop/high_pipeline_factory_and_compiler.md` — Phase 3-5 (Compiler + Deploy)
13. `spatial/high_voice_ai_livekit_telephony.md` — Phase 4-5 (Phone SIP + Production)
14. `unity/high_enterprise_analytics_platform.md` — Analytics + observability

---

## Three-Speed Commercial Model

```
┌──────────────────────────────────────────────────────────────────┐
│                                                                   │
│  🟢 Tier 1: ЛОПАТА (Shovel)                                      │
│  One-off scripts, PydanticAI bots, serverless                     │
│  Price: $500-$2,000 fixed fee                                     │
│  No ContextUnity infrastructure needed                            │
│                                                                   │
│  🟡 Tier 2: ОРЕНДА ЕКСКАВАТОРА (SaaS)                            │
│  Multi-tenant API on YOUR cluster                                 │
│  Endpoints: api.contextrouter.net/v1/{tenant}/...                 │
│  Price: Usage-based ($X per 1K calls + storage + voice minutes)   │
│  Client gets: API key + docs                                      │
│                                                                   │
│  🔴 Tier 3: ПРОДАЖ ЗАВОДУ (Enterprise License)                    │
│  Compiled binaries in Docker + Ed25519 license                     │
│  Client gets own grpc.{client}.contextrouter.net                   │
│  Price: $10K-$100K/year + support                                 │
│  Deliverables: Docker + license.json + deploy script              │
│                                                                   │
└──────────────────────────────────────────────────────────────────┘
```

---

## Security Posture

| Layer | Mechanism | Status |
|-------|-----------|--------|
| **Identity** | ContextToken (Ed25519 signed) | ✅ Implemented |
| **Transport** | gRPC + mTLS via `contextshield.tls` | ✅ Implemented (Shield `tls.py` + Ansible cert deploy) |
| **Secrets** | Shield Secrets subsystem (Protocol + gRPC handlers + EnvSecretStore) | ⏳ Partial (env backend done; PgSecretStore, Vault, Encrypt/Decrypt pending) |
| **Privacy** | ContextZero PII masking | ✅ Implemented (+ project custom rules) |
| **Audit** | Agent traces in Brain | ✅ Implemented |
| **Binary Protection** | Nuitka AOT compilation | 📋 Planned |
| **License** | Ed25519 signed JSON | 📋 Planned |
| **Pentest** | External AppSec engagement | 📋 Planned |
| **HITL** | ToolRisk classification + Telegram approval | 📋 Planned |

---

## Completion Stats

| Domain | Active Plans | Completed Plans | Total |
|--------|-------------|-----------------|-------|
| Router | 5 | 22 | 27 |
| Brain | 1 (+ 1 done) | 9 | 11 |
| Shield | 3 | 8 | 11 |
| Zero | 0 | 4 | 4 |
| Commerce | 1 | 4 | 5 |
| Spatial | 3 (+ 1 superseded) | 0 | 4 |
| Workshop | 1 | 0 | 1 |
| View | 1 | 0 | 1 |
| Core | 0 | 9 | 9 |
| Unity | 9 | 2 | 11 |
| Cross-cutting | 2 | 0 | 2 |
| **Total** | **26** | **58** | **86** |

---

## Key Metrics to Track

| Metric | Target | Measurement |
|--------|--------|-------------|
| gRPC mesh latency (p99) | < 50ms | `grpc.contextrouter.net` Langfuse traces |
| Sandbox boot time | < 3s | Temporal activity metrics |
| Voice round-trip latency | < 3s (incl. LLM) | LiveKit agent timing |
| SaaS tenant provisioning | < 30s | CLI timing |
| License verification | < 100ms cold, < 1ms cached | Startup timing |
| Pipeline compile time | < 30s simple blueprint | CLI timing |
| Zero-downtime deploy | 100% | Ansible + health checks |
