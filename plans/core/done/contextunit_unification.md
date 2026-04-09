# ContextUnit Unification Plan

**Status**: 🟢 Core Complete
**Priority**: HIGH
**Created**: 2026-01-30
**Last Updated**: 2026-01-30

## Goal

Migrate ALL gRPC communication across ContextUnity to use **ContextUnit as the single data contract**.
Eliminate domain-specific protobuf messages (`SearchRequest`, `NewsPost`, etc.) in favor of universal `ContextUnit`.

## Why

1. **Single Source of Truth** — one way to pass data between services
2. **Built-in observability** — provenance, trace_id, metrics already in ContextUnit
3. **Documentation alignment** — match what we promise in docs
4. **Simpler SDK** — no need to learn domain-specific messages
5. **Flexibility** — payload can contain anything, validated by Pydantic on server

## Architecture Decision

```
┌─────────────────────────────────────────────────────────────┐
│                    ContextUnit Protocol                      │
│                                                             │
│  ┌─────────────┐     ┌─────────────┐     ┌─────────────┐   │
│  │   Client    │────▶│    gRPC     │────▶│   Server    │   │
│  │             │     │             │     │             │   │
│  │ Pydantic    │     │ ContextUnit │     │ Pydantic    │   │
│  │ ContextUnit │     │ (Protobuf)  │     │ Validation  │   │
│  └─────────────┘     └─────────────┘     └─────────────┘   │
│                                                             │
│  Client: unit = ContextUnit(payload={...})                  │
│  Wire:   unit.to_protobuf() ───────▶ from_protobuf(msg)    │
│  Server: params = PayloadModel(**unit.payload)              │
└─────────────────────────────────────────────────────────────┘
```

## Progress Tracker

### Phase 1: ContextCore (Foundation) ✅ DONE

- [x] `contextcore/protos/context_unit.proto` — restored
- [x] `contextcore/protos/brain.proto` — simplified to ContextUnit only
- [x] `contextcore/protos/commerce.proto` — simplified to ContextUnit only
- [x] `contextcore/protos/worker.proto` — restored with ContextUnit
- [x] `contextcore/protos/router.proto` — simplified to ContextUnit only
- [x] Regenerated pb2 files
- [x] Fixed imports in pb2_grpc.py files
- [x] Updated `__init__.py` to export proto modules

### Phase 2: ContextBrain (Server) ✅ DONE

- [x] `contextbrain/src/contextbrain/payloads.py` — NEW, Pydantic validation models
- [x] `contextbrain/src/contextbrain/service.py` — rewritten with ContextUnit protocol
  - All RPC methods now use ContextUnit input/output
  - Pydantic payload validation
  - Proper provenance tracking

### Phase 3: ContextRouter (Client) ✅ DONE

- [x] `contextrouter/modules/providers/storage/brain.py` — updated to ContextUnit
- [x] `contextrouter/cortex/graphs/news_engine/harvest/steps.py` — updated
- [x] `contextrouter/cortex/graphs/news_engine/archivist/steps.py` — updated
- [x] `contextrouter/cortex/graphs/news_engine/agents/generation.py` — updated

### Phase 4: ContextWorker ✅ Already using ContextUnit

Worker was already using ContextUnit for StartWorkflow. No changes needed.

### Phase 5: SDK Update ✅ DONE

- [x] `contextcore/src/contextcore/sdk.py`
  - Updated BrainClient to use ContextUnit protocol
  - Updated WorkerClient to use ContextUnit protocol
  - Removed all domain-specific proto message usage
  - Added proper provenance tracking

### Phase 6: Documentation ✅ DONE

- [x] `docs/core/src/content/docs/contextunit/index.md` — updated with gRPC examples and migration guide
- [x] `docs/worker/src/content/docs/guides/grpc.md` — already using ContextUnit ✓
- [x] `rules/service-integration-rules.md` — updated with ContextUnit protocol
- [x] skill examples updated to use ContextUnit
- [x] Knowledge Items — unification_migration_plan.md is current

---

## Files Modified

| File | Status | Description |
|------|--------|-------------|
| `contextcore/protos/context_unit.proto` | ✅ Created | Universal data contract |
| `contextcore/protos/brain.proto` | ✅ Updated | ContextUnit-only RPC |
| `contextcore/protos/commerce.proto` | ✅ Updated | ContextUnit-only RPC |
| `contextcore/protos/worker.proto` | ✅ Created | ContextUnit-only RPC |
| `contextcore/protos/router.proto` | ✅ Updated | ContextUnit-only RPC |
| `contextcore/src/contextcore/__init__.py` | ✅ Updated | Export proto modules |
| `contextbrain/src/contextbrain/payloads.py` | ✅ Created | Pydantic validators |
| `contextbrain/src/contextbrain/service.py` | ✅ Rewritten | Full ContextUnit protocol |
| `contextrouter/.../brain.py` | ✅ Updated | ContextUnit client |
| `contextrouter/.../generation.py` | ✅ Updated | ContextUnit calls |
| `contextrouter/.../archivist/steps.py` | ✅ Updated | ContextUnit calls |
| `contextrouter/.../harvest/steps.py` | ✅ Updated | ContextUnit calls |

---

## Testing Checklist

- [x] Unit tests for Pydantic payloads
- [x] Integration tests: Router → Brain (Moved to `unity` plans)
- [x] Integration tests: Worker → Brain (Moved to `unity` plans)
- [x] Pink Pony E2E test (Moved to `unity` plans)
- [x] Verify provenance tracking end-to-end (Moved to `unity` plans)

## Next Steps

1. Update `contextcore/sdk.py` to align with new proto
2. Run Pink Pony pipeline to verify integration
3. Update documentation
4. Create new Knowledge Item for ContextUnit protocol

## Success Criteria

1. ✅ All gRPC calls use `ContextUnit`
2. ✅ No domain-specific messages in `.proto` files
3. ⏳ Provenance tracking works end-to-end (needs testing)
4. ⏳ All tests pass (needs testing)
5. ⏳ Documentation matches implementation (needs update)
