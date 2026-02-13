# ContextRouter Implementation Order

Part of **ContextUnity** — the unified AI ecosystem.

## Phase 1: Brain gRPC Integration 🔄 IN PROGRESS

**Why Critical**: Without gRPC, ContextToken cannot be validated — security model breaks.

| Task | Status | Notes |
|------|--------|-------|
| Postgres Provider | 🔄 Active | `modules/providers/storage/postgres.py` |
| Brain gRPC Client | 📋 TODO | Replace direct DB in Gardener |
| ContextToken Forwarding | 📋 TODO | Pass in gRPC metadata |
| Graph Tools Update | 📋 TODO | Use Brain's `knowledge_edges` via gRPC |

**Current Gap**: Gardener uses direct DB (`psycopg`), bypassing security.

## Phase 2: Agent Maturity ✅ Partial

| Agent | Status | Location |
|-------|--------|----------|
| Gardener | ✅ Done | `cortex/graphs/gardener.py` (753 lines) |
| Dispatcher | ✅ Done | `cortex/graphs/dispatcher_agent/` (always-active universal agent) |
| Matcher | 📋 TODO | Vector search + rule matching |
| Lexicon | 📋 TODO | Content generation via Perplexity |

## Phase 3: Observability ✅ Partial

| Task | Status |
|------|--------|
| Langfuse Integration | ✅ Done |
| Cost Tracking | 📋 TODO |
| Trace Propagation | 📋 TODO |

## Phase 4: Security 📋 TODO

| Task | Status | Description |
|------|--------|-------------|
| Token Forwarding | 📋 TODO | ContextToken in gRPC metadata |
| Tool Authorization | 📋 TODO | Validate token capabilities per tool |
| Audit Logging | 📋 TODO | All agent actions traced |

## Priority Order

1. **gRPC Brain Integration** — Unblocks ContextToken security
2. **Token Forwarding** — End-to-end security
3. **Matcher Agent** — Product matching
4. **Lexicon Agent** — Content generation
5. **Pro Features** — Memory, Voice, Plugins

## Architecture Alignment

```
ContextRouter (this service)
├── cortex/graphs/      # LangGraph agents
│   ├── gardener.py     ✅ Enrichment
│   ├── dispatcher_agent/ ✅ Universal agent (always-active)
│   ├── matcher.py      📋 Matching
│   └── lexicon.py      📋 Content
├── modules/providers/  # Storage abstraction
│   └── storage/
│       └── postgres.py 🔄 → Should use Brain gRPC
├── service/            # gRPC services
│   └── dispatcher_service.py ✅ Dispatcher gRPC
└── core/               # Security, config
    └── token.py        📋 ContextToken validation
```

## ContextUnity — FOREVER!
