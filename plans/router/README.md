# ContextRouter Plans

Part of **ContextUnity** ecosystem — the unified AI platform that brings all services together.

## Role of ContextRouter

ContextRouter is the **AI Gateway** — the reasoning and orchestration engine of ContextUnity:

- **LangGraph Agents**: Gardener, Matcher, Lexicon (in `cortex/graphs/`)
- **RAG Retrieval**: Calls Brain gRPC for hybrid search
- **Tool Orchestration**: MCP client, Commerce tools, Google tools
- **Security**: Validates and forwards `ContextToken` to downstream services

## Active Plans (11 files)

| Plan | Priority | Description |
|------|----------|-------------|
| `IMPLEMENTATION-ORDER.md` | Master | Phased roadmap |
| `retrieval-architecture.md` | High | RAG pipeline via Brain gRPC |
| `dispatcher-agent-implementation.md` | ✅ Complete | Always-active universal agent with all tools |
| `high-unified-memory-architecture.md` | Pro | 5-layer memory system |
| `mid-multi-instance-scaling.md` | Future | Redis/Firestore shared state |
| `high-plugin-architecture.md` | Future | YAML-based plugin system |
| `high-observability-provenance-tracing.md` | High | End-to-end tracing |
| `high-google-voice-personal-assistant.md` | Pro | Voice I/O (STT/TTS) |
| `high-rag-settings-evaluation-framework.md` | DevTool | RAG config sweeps |
| `low-gcs-fuse-assets.md` | Infra | GCS mount for assets |
| `high-pro-postgres-memory-suite.md` | Pro | Memory analytics |

## Current Status (2026-01)

### ✅ Completed

| Component | Location |
|-----------|----------|
| Gardener Graph | `cortex/graphs/gardener.py` (753 lines) |
| Dispatcher Agent | `cortex/graphs/dispatcher_agent/` (always-active universal agent) |
| Brain Integration | `modules/providers/storage/postgres.py` |
| Langfuse Integration | Observability |

### 🔄 In Progress

| Task | Status |
|------|--------|
| Matcher Graph | Design phase |
| gRPC Brain Integration | Needed for ContextToken |

### 📋 Pending

- Lexicon Agent (content generation)
- Plugin System (YAML-based)
- Voice Mode (STT/TTS)
- Multi-instance scaling

## Dependency on Brain gRPC

**CRITICAL**: Router MUST use Brain gRPC for all data access to enable ContextToken validation.

```
Router → gRPC → Brain → Postgres
       ↑
  ContextToken validated here
```

Direct DB access (currently in Gardener) is a temporary measure that bypasses security.

## Archived Plans

The following were moved to `plans/archive/` as meta-plans or deferred features:
- `high-enterprise-first-architecture.md` (meta-plan)
- `high-federated-edge-deployment.md` (future enterprise)
- `high-integration-boundaries-extensibility.md` (meta-plan)
- `high-websocket-architecture.md` (deferred)
- `mid-multi-instance-safe-state.md` (merged into scaling)
- `high-memory-cache-transition.md` (merged into unified-memory)

## ContextUnity Integration

ContextRouter is a core component of the **ContextUnity** ecosystem:

```
                    ┌──────────────────┐
                    │  ContextUnity    │
                    │  (Orchestrator)  │
                    └────────┬─────────┘
                             │
       ┌─────────────────────┼─────────────────────┐
       │                     │                     │
       ▼                     ▼                     ▼
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│ContextRouter │────►│ContextBrain  │     │ContextWorker │
│  (Gateway)   │◄───▶│  (Memory)    │◄────│   (Jobs)     │
└──────────────┘     └──────────────┘     └──────────────┘
       │                                         │
       ▼                                         ▼
┌──────────────┐                         ┌──────────────┐
│ContextCore   │                         │ContextComm.  │
│  (Protos)    │                         │  (PIM)       │
└──────────────┘                         └──────────────┘
```

**CONTEXT UNITY — Synergy of all services!**