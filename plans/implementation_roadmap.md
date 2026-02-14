# Implementation Roadmap — Memory, Traces, Access Control

> **Status**: IN PROGRESS (Sprint 1 ✅ DONE, Sprint 2 ✅ DONE)
> **Updated**: 2026-02-14
> **Scope**: All services
> **Master Plan**: This document defines the execution ORDER across three streams.

---

## Dependency Graph

```
 Memory Phase 1          Access Control Phase A
 (SDK + Schema)          (Permission Registry)
      │                        │
      ▼                        │
 Memory Phase 2          ◄─────┘
 (Memory Tools +         Access Control Phase B
  Traces Phase 1)        (Router Permissions)
      │                        │
      ▼                        ▼
 Traces Phase 2          Access Control Phase C
 (reflect_interaction    (Brain Enforcement)
  + Shield events)             │
      │                        │
      ▼                        ▼
 Memory Phase 3          Access Control Phase D
 (Redis → Brain)         (Admin Integration)
      │                        │
      ▼                        ▼
 Memory Phase 4 + 5      ─── PRODUCTION READY ───
 (Admin + Retention)
```

---

## Sprint 1 — Foundation (Day 1-2)

### 1.1 Access Control: Permission Registry [AC-A] ✅ DONE

> **Ref**: `plans/core/access_control_architecture.md` Section 4, Phase A

| # | Task | File | Status |
|---|------|------|--------|
| 1 | Create `Permissions` class with 25 constants | `contextcore/permissions.py` | ✅ |
| 2 | Add `expand_permissions()` for inheritance | `contextcore/permissions.py` | ✅ |
| 3 | Add `PROJECT_PROFILES` + `NAMESPACE_PROFILES` | `contextcore/permissions.py` | ✅ |
| 4 | Dynamic builders: `.tool()`, `.graph()`, `.service()` | `contextcore/permissions.py` | ✅ |
| 5 | Tool scope system: `ToolScope`, `ToolRisk`, `ToolPolicy` | `contextcore/permissions.py` | ✅ |
| 6 | Helpers: `has_tool_access`, `has_graph_access`, `has_tool_scope_access`, `check_tool_scope` | `contextcore/permissions.py` | ✅ |
| 7 | `DEFAULT_TOOL_POLICIES` (sql, execute_cmd, file) | `contextcore/permissions.py` | ✅ |
| 8 | Add `user_id`, `agent_id`, `user_namespace` to `ContextToken` | `contextcore/tokens.py` | ✅ |
| 9 | Update serialization with backward compat | `contextcore/token_utils.py` | ✅ |
| 10 | Export from `contextcore/__init__.py` | `contextcore/__init__.py` | ✅ |
| 11 | Tests (229 passed) | `contextcore/tests/test_permissions.py` | ✅ |

**Deliverable**: `Permissions.tool("sql", "read")`, `check_tool_scope()`, `has_tool_scope_access()` — full AC primitives available.

### 1.2 Memory: SDK Gap Fix + Schema Fix [MEM-1] ✅ DONE

> **Ref**: `plans/brain/agent_memory_system.md` Section 10, Phase 1

| # | Task | File | Status |
|---|------|------|--------|
| 1 | `GetRecentEpisodes`, `GetUserFacts` RPCs in `brain.proto` | `protos/brain.proto` | ✅ (pre-existing) |
| 2 | `LogTrace`, `GetTraces` RPCs in `brain.proto` | `protos/brain.proto` | ✅ |
| 3 | Compile protos | `./compile_protos.sh` | ✅ |
| 4 | Migration `0008`: `agent_traces` table | `contextbrain/migrations/` | ✅ |
| 5 | Migration `0007`: `tenant_id` on `user_facts` | `contextbrain/migrations/` | ✅ (pre-existing) |
| 6 | `MemoryMixin` in BrainClient SDK | `contextcore/sdk/brain/memory.py` | ✅ (pre-existing) |
| 7 | `add_episode`, `get_recent_episodes`, `upsert_fact`, `get_user_facts` | `contextcore/sdk/brain/memory.py` | ✅ (pre-existing) |
| 8 | `TraceMixin` in BrainClient SDK | `contextcore/sdk/brain/traces.py` | ✅ |
| 9 | `log_trace`, `get_traces` methods | `contextcore/sdk/brain/traces.py` | ✅ |
| 10 | `BrainClient` composition updated | `contextcore/sdk/brain/__init__.py` | ✅ |
| 11 | Brain handlers: `MemoryHandlersMixin` | `contextbrain/service/handlers/memory.py` | ✅ (pre-existing) |
| 12 | Brain handlers: `TraceHandlersMixin` | `contextbrain/service/handlers/traces.py` | ✅ |
| 13 | Brain storage: `TracesMixin` (postgres ops) | `contextbrain/storage/postgres/store/traces.py` | ✅ |
| 14 | `upsert_fact()` requires `tenant_id` | `contextbrain/storage/episodes.py` | ✅ (pre-existing) |
| 15 | Tests: 229 core + 86 brain passed | various | ✅ |

**Deliverable**: `brain.add_episode()`, `brain.get_user_facts()`, `brain.log_trace()` work end-to-end.

---

## Sprint 2 — Wiring (Day 3-4)

### 2.1 Memory: Tools + Compile Context [MEM-2] ✅ DONE

> **Ref**: `plans/brain/agent_memory_system.md` Section 10, Phase 2

| # | Task | File | Status |
|---|------|------|--------|
| 1 | `brain_memory_tools.py` (4 tools) | `contextrouter/modules/tools/brain_memory_tools.py` | ✅ |
| 2 | Auto-register in `discover_all_tools()` | `contextrouter/modules/tools/__init__.py` | ✅ |
| 3 | `MemoryManager.compile_context()` fully wired | `contextrouter/core/memory.py` | ✅ (pre-existing) |
| 4 | Tests: 206 passed, 0 warnings | `contextrouter/tests/` | ✅ |

### 2.2 Traces: reflect_interaction + Shield events [TRC-1] ✅ DONE

> **Ref**: `plans/router/trace_handling_architecture.md` Sections 3-6

| # | Task | File | Status |
|---|------|------|--------|
| 1 | `reflect_interaction()` END node (enhanced) | `rag_retrieval/reflect.py` | ✅ |
| 2 | Capture: tool_calls, token_usage, timing | (same) | ✅ |
| 3 | Already wired in RAG graph | `rag_retrieval/graph.py` | ✅ (pre-existing) |
| 4 | `reflect_dispatcher()` wired into Dispatcher | `dispatcher_agent/builder.py` | ✅ |
| 5 | Shield security_flags — placeholder for Shield integration | reflect nodes | ⏳ (deferred to Shield sprint) |
| 6 | `brain.log_trace()` called in both reflect nodes | reflect.py, builder.py | ✅ |
| 7 | `brain.add_episode()` called in reflect | reflect.py | ✅ |
| 8 | Tests: 206 passed, 0 warnings | `contextrouter/tests/` | ✅ |
| 🐛 | Fixed `_index_tool_in_brain` unawaited coroutine | `tools/__init__.py` | ✅ |

### 2.3 Access Control: Router Permissions [AC-B] ✅ DONE

> **Ref**: `plans/core/access_control_architecture.md` Section 4, Phase B

| # | Task | File | Status |
|---|------|------|--------|
| 1 | `SecurityPoliciesConfig` uses `Permissions.*` + `default_permissions` | `core/config/security.py` | ✅ |
| 2 | `chat.py` mints token with full `default_permissions` | `cortex/runners/chat.py` | ✅ |
| 3 | `has_graph_access("rag")` check before graph invoke/stream | `cortex/runners/chat.py` | ✅ |
| 4 | `security_guard_node` uses `has_tool_access()` from token | `dispatcher_agent/builder.py` | ✅ |
| 5 | Tool operation → scope classifier — deferred to Shield sprint | — | ⏳ |
| 6 | `check_tool_scope()` + HITL interrupt — deferred to Shield sprint | — | ⏳ |
| 7 | HITL interrupt mechanism — deferred to Shield sprint | — | ⏳ |
| 8 | `extract_tool_names(token.permissions)` → `allowed_tools` | `cortex/services/dispatcher.py` | ✅ |
| 9 | Token propagation via state | `dispatcher_agent/builder.py` | ✅ (pre-existing) |
| 10 | Tests: 206 passed, 0 warnings + 229 core passed | `tests/` | ✅ |

### 2.4 Sprint 2 Completion: Documentation Update 📝 ✅ DONE

| # | Task | File | Status |
|---|------|------|--------|
| 1 | Update `contextcore-fulldoc.md` (permissions, memory, traces) | `contextcore-fulldoc.md` | ✅ |
| 2 | Update `contextrouter-fulldoc.md` (security_guard, tool access, traces, memory tools) | `contextrouter-fulldoc.md` | ✅ |
| 3 | Update Starlight docs site — deferred to next doc cycle | `docs-site/` | ⏳ |

---

## Sprint 3 — Enforcement (Day 5-6)

### 3.1 Access Control: Brain Enforcement [AC-C] ✅ DONE

> **Ref**: `plans/core/access_control_architecture.md` Section 5, Phase C

| # | Task | File | Status |
|---|------|------|--------|
| 1 | Add gRPC interceptor for token validation | `contextbrain/service/interceptors.py` | ✅ |
| 2 | Define RPC → required permission mapping | `contextbrain/service/interceptors.py` | ✅ |
| 3 | Validate `can_access_tenant()` per request | `handlers/memory.py`, `handlers/traces.py` | ✅ |
| 4 | Unsigned mode: skip checks, log warning | `interceptors.py`, `helpers.py` | ✅ |
| 5 | Domain-specific permissions (memory:write, trace:read, etc.) | All handlers | ✅ |
| 6 | Tests: permission denied, tenant mismatch, RPC mapping | `tests/test_interceptors.py` (22 tests) | ✅ |

### 3.2 Brain Working Memory + Agent Memory Migration [MEM-3] ✅ DONE

> **Ref**: `plans/brain/agent_memory_system.md` Section 8 (revised) + Section 10, Phase 3
> **Note**: Redis stays in Router for compute state (checkpoints, rate-limiting, cache).
> Only persistent agent memory migrates to Brain gRPC.

| # | Task | File | Status |
|---|------|------|--------|
| 1 | Add Redis connection pool to Brain (`BRAIN_REDIS_URL`) | `contextbrain/core/config/redis.py` | ✅ |
| 2 | Implement `SetWorkingMemory`/`GetWorkingMemory` RPCs | `service/handlers/working_memory.py` | ✅ |
| 3 | Redis store with tenant-isolated cache keys | `storage/redis_store.py` | ✅ |
| 4 | Deprecate `redis_memory.py` tools in Router | `contextrouter/modules/tools/redis_memory.py` | ✅ |
| 5 | Working memory payloads | `payloads.py` | ✅ |
| 6 | Apply cache key design (tenant isolation) | `wm:{tenant}:{session}:{key}` | ✅ |
| 7 | Wire into BrainService + interceptor map | `brain_service.py`, `interceptors.py` | ✅ |

### 3.3 Sprint 3 Completion: Documentation Update 📝

| # | Task | File |
|---|------|------|
| 1 | Update `contextbrain-fulldoc.md` (interceptors, tenant isolation, memory) | `docs/` |
| 2 | Update `contextcore-fulldoc.md` if needed | `docs/` |
| 3 | Update Starlight docs site: Brain security, memory API | `docs-site/` |

---

## Sprint 4 — Admin & Polish (Day 7-8)

### 4.1 Access Control: Admin Integration [AC-D]

| # | Task | File | Est |
|---|------|------|-----|
| 1 | ContextView: Agent permission profiles (dropdown) | `contextview/admin/` | 1h |
| 2 | Agent permissions → cached in Router | `contextrouter/core/agent_config_cache.py` | 1h |
| 3 | `mint_root()` reads agent max perms, intersects | `chat.py` | 30m |
| 4 | MCP tool: `update_agent_permissions(profile="rag_full")` | `contextview/mcp/server.py` | 30m |
| 5 | Tests | | 1h |

### 4.2 Memory & Traces: Admin Visibility [MEM-4 / TRC-2]

| # | Task | File | Est |
|---|------|------|-----|
| 1 | Wire `GetTraces` into AdminService | `contextview/service/admin_service.py` | 30m |
| 2 | Wire `GetRecentEpisodes`/`GetUserFacts` into Admin | `contextview/service/admin_service.py` | 30m |
| 3 | Langfuse trace_id cross-reference | `admin_service.py` | 30m |
| 4 | MCP tools for trace/memory browsing | `contextview/mcp/server.py` | 45m |
| 5 | Tests | | 45m |

### 4.3 Sprint 4 Completion: Documentation Update 📝

| # | Task | File |
|---|------|------|
| 1 | Update ALL fulldocs for changed services | `docs/` |
| 2 | Update Starlight docs site: admin, memory, traces pages | `docs-site/` |
| 3 | Final cross-check: plan ↔ implementation alignment | all plans |

---

## Sprint 5 — Future (Deferred)

### 5.1 Memory: Retention & Distillation [MEM-5]

- Worker schedule: daily episodic cleanup (30-day window)
- LLM-based fact distillation from old episodes
- Semantic cache warm-up

### 5.2 Access Control: Advanced (Shield-backed)

- DelegationChain (multi-block attenuation)
- PolicyEngine (rule-based authorization in Shield)
- RevocationStore (Redis-backed instant revocation)
- KMS/HSM signing backends

---

## Cross-Reference

| Plan | Location | Status |
|------|----------|--------|
| **Access Control Architecture** | `plans/core/access_control_architecture.md` | NEW |
| **Agent Memory System** | `plans/brain/agent_memory_system.md` | UPDATED |
| **Trace Handling Architecture** | `plans/router/trace_handling_architecture.md` | ACTIVE |
| **Core/Shield Split** | `plans/shield/core_shield_split.md` | DONE |
| **RAG Security (original)** | `plans/archive/high_contextrouter_rag_security.md` | ARCHIVED → consolidated here |
| **Secure Dispatcher** | `plans/router/secure_dispatcher_analysis.md` | ARCHIVED → tool perms consolidated here |

---

## Definition of Done (All Streams)

### Memory ✓
- [ ] `brain.add_episode()` works in gRPC and local mode
- [ ] `brain.get_recent_episodes()` returns real data
- [ ] `brain.upsert_fact()` persists with tenant isolation
- [ ] `brain.get_user_facts()` returns real data
- [ ] `MemoryManager.compile_context()` includes real data
- [ ] `brain_memory_tools.py` in `discover_all_tools()`
- [ ] Redis managed by Brain (Phase 3+)

### Traces ✓
- [ ] `agent_traces` table created and migrated
- [ ] `reflect_interaction()` persists traces + episodes
- [ ] Shield security events enriched into traces
- [ ] At least 1 graph (RAG) produces traces end-to-end
- [ ] Admin can read traces via gRPC
- [ ] Langfuse cross-reference works

### Access Control ✓
- [x] `Permissions` class defines all permission strings (25+)
- [x] Dynamic builders: `.tool()`, `.graph()`, `.service()`
- [x] Tool scope system: `ToolScope`, `ToolRisk`, `ToolPolicy`, `check_tool_scope()`
- [x] Token identity: `user_id`, `agent_id`, `user_namespace`
- [x] 229 tests pass
- [ ] Token minting uses full permission set
- [ ] Brain validates permissions via interceptor
- [ ] Brain validates tenant isolation
- [ ] Graph invocation requires `graph:{name}` permission
- [ ] Tool permissions enforced via token (not just state)
- [ ] Tool scope enforcement in security_guard_node
- [ ] HITL mechanism for `ToolRisk.CONFIRM`
- [ ] Agent.permissions from ContextView → runtime token
- [ ] Unsigned mode works (all perms granted)
- [ ] All existing tests pass
- [ ] 📝 All fulldocs updated for changed services
- [ ] 📝 Starlight docs site updated
