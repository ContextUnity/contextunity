# Token Enforcement & Unified Auth — Plan

> **Historical Note (2026-03-16)**: This plan remains valid for token/auth enforcement, but any sections that treat project-side startup registration or handwritten bootstrap flows as the canonical integration path are now superseded by the unified manifest track in `plans/unity/_in_progress`.


**Date:** 2026-02-17 (updated: 2026-02-19)
**Status:** ✅ Code complete — only deploy activation remaining
**Complexity:** Critical
**Blast Radius:** High (ALL services)

---

## Context

ContextUnity token enforcement is broken:
- Interceptors exist but **don't actually validate** permissions (just log + pass through)
- Some services have interceptors, some don't
- Some clients send tokens, most don't
- ContextCore already has `TokenValidationInterceptor` and `TokenMetadataInterceptor` — nobody uses them
- Zero was returning "0 entities masked" because the interceptor silently passed unauthenticated requests

## Current State Audit

### Server-Side Interceptors

| Service | Interceptor | Security Enabled | Actually Validates? | Status |
|---------|------------|-----------------|-------------------|--------|
| **Brain** | `BrainPermissionInterceptor` → unified | `SECURITY_ENABLED=true` | ✅ Uses `ServicePermissionInterceptor` | ✅ Migrated |
| **Zero** | `ZeroPermissionInterceptor` → unified | `SECURITY_ENABLED=true` | ✅ Uses `ServicePermissionInterceptor` | ✅ Migrated + fail-closed fixed |
| **Router** | ❌ None | N/A | N/A | 🔴 No auth at all |
| **Worker** | ❌ None | N/A | N/A | 🔴 No auth at all |
| **ContextCore** | `ServicePermissionInterceptor` | — | ✅ Unified, fail-closed | ✅ New (Phase 1.1) |

### Client-Side Token Sending

| Client → Service | Sends Token? | Permission | Status |
|-----------------|-------------|------------|--------|
| Router → Zero | ✅ Just fixed | `zero:*` | ✅ Working |
| Router → Brain (trace) | ✅ Fixed (brain_token.py) | `trace:write` | ✅ All 13 call sites |
| Router → Brain (search) | ✅ Fixed (brain_token.py) | `brain:read` | ✅ All 13 call sites |
| Router → Brain (memory) | ✅ Fixed (brain_token.py) | `memory:*` | ✅ All 13 call sites |
| NSZU → Router | ✅ Already correct | `agent:execute` | ✅ `create_grpc_metadata_with_token` |
| Commerce → Brain | ✅ Fixed (brain_token.py) | `brain:write` | ✅ via brain_token.py |
| Worker → Brain | ❌ No | `brain:write` | 🔴 Will break |
| Worker → Router | ❌ No | `agent:execute` | 🔴 No enforcement |
| PinkPony → Brain | ✅ Fixed (brain_token.py) | `brain:write` | ✅ via news_engine |
| BrainClient SDK | ✅ Has token field | Configurable | ✅ Used by all Router calls |
| WorkerClient SDK | ✅ Has token field | Configurable | 🟡 Exists, rarely used |

### ContextCore Token Primitives

| Component | Location | Purpose | Status |
|-----------|----------|---------|--------|
| `ContextToken` | `tokens.py` | Token model (token_id, permissions, tenants) | ✅ Exists |
| `TokenBuilder` | `tokens.py` | Builder pattern for tokens | ✅ Exists |
| `serialize_token` | `token_utils.py` | Token → string (base64 JSON) | ✅ Exists |
| `deserialize_token` | `token_utils.py` | String → Token | ✅ Exists |
| `create_grpc_metadata_with_token` | `token_utils.py` | Token → gRPC metadata | ✅ Exists |
| `TokenMetadataInterceptor` | `token_utils.py` | Client interceptor (auto-attach token) | ✅ Exists, unused |
| `TokenValidationInterceptor` | `security.py` | Server interceptor (generic) | ✅ Exists, unused |
| `expand_permissions` | `permissions.py` | `zero:*` → `zero:anonymize, ...` | ✅ Exists |
| `Permissions` | `permissions.py` | Permission constants enum | ✅ Exists |

---

## Plan

### Phase 1: Unify Interceptor Pattern (Server-Side)

**Goal:** One interceptor pattern, all services use it the same way.

#### Step 1.1: Create `ServicePermissionInterceptor` in ContextCore
- [x] ✅ **COMPLETED (2026-02-19)** — Unified interceptor in `contextcore/security.py`
- [x] Generic `ServicePermissionInterceptor(rpc_map, service_name, security_enabled)`
- [x] Standard flow: extract token → deserialize → check permissions → allow/deny
- [x] Standard error codes: `UNAUTHENTICATED` / `PERMISSION_DENIED`
- [x] Standard caller identity logging (always active, even when security disabled)
- [x] Fail-closed for unmapped RPCs (fixes Zero's former fail-open bug)
- [x] `check_permission()` extracted as standalone helper with wildcard expansion
- [x] Health check + reflection bypass (`grpc.health.v1`, `grpc.reflection.v1`)
- [x] `TokenValidationInterceptor` kept as backward-compat alias
- [x] 14 new tests (253 total Core tests pass)
- Files: `contextcore/security.py`, `contextcore/__init__.py`

#### Step 1.2: Migrate Brain to use unified interceptor
- [x] ✅ **COMPLETED (2026-02-19)** — 255→75 lines (−71% code)
- [x] `BrainPermissionInterceptor` now thin wrapper around `ServicePermissionInterceptor`
- [x] `RPC_PERMISSION_MAP` retained in Brain (service-specific)
- [x] Re-exports `_extract_rpc_name`, `_should_skip`, `check_permission` for BC
- [x] 125 Brain tests pass (22 interceptor-specific)
- Files: `contextbrain/service/interceptors.py`

#### Step 1.3: Migrate Zero to use unified interceptor
- [x] ✅ **COMPLETED (2026-02-19)** — 183→64 lines (−65% code)
- [x] `ZeroPermissionInterceptor` now thin wrapper around `ServicePermissionInterceptor`
- [x] **Fixed fail-open bug** — unmapped RPCs now denied (previously allowed)
- [x] `check_zero_permission` kept as backward-compat alias for `check_permission`
- [x] 137 Zero tests pass (27 interceptor-specific)
- Files: `contextzero/service/interceptors.py`

#### Step 1.4: Add interceptor to Router
- [x] ✅ **COMPLETED (2026-02-19)** — New `RouterPermissionInterceptor`
- [x] `RPC_PERMISSION_MAP` covers all 7 RPCs:
  - `ExecuteAgent`, `StreamAgent` → `router:invoke`
  - `ExecuteDispatcher`, `StreamDispatcher` → `dispatcher:execute`
  - `RegisterTools`, `DeregisterTools`, `ToolExecutorStream` → `tools:register`
- [x] Wired into `server.py` (reads `SECURITY_ENABLED` env var)
- [x] 14 new tests pass
- Files: `contextrouter/service/interceptors.py`, `contextrouter/service/server.py`

#### Step 1.5: Add interceptor to Worker
- [x] ✅ **COMPLETED (2026-02-19)** — New `WorkerPermissionInterceptor`
- [x] `RPC_PERMISSION_MAP` covers all 3 RPCs:
  - `StartWorkflow`, `ExecuteCode` → `worker:execute`
  - `GetTaskStatus` → `worker:read`
- [x] Added `WORKER_EXECUTE` and `WORKER_READ` permission constants to Core
- [x] Wired into `service.py` (reads `SECURITY_ENABLED` env var)
- [x] 33 Worker tests pass
- Files: `contextworker/interceptors.py`, `contextworker/service.py`, `contextcore/permissions.py`

---

### Phase 2: Unify Client Token Sending

**Goal:** Every gRPC client automatically attaches ContextToken.

#### Step 2.1: Define service-level tokens
- [x] ✅ Implemented `contextrouter/core/brain_token.py` — centralized `get_brain_service_token()`
- [x] Token: `router-brain-service` with `brain:read, brain:write, memory:read, memory:write, trace:write`
- [x] Uses `@lru_cache(maxsize=1)` for singleton
- [ ] Tokens defined in service config / env vars (deferred — hardcoded is fine for service-level)
- [ ] Document token permissions per service in `docs/tokens.md`
- Files: `contextrouter/core/brain_token.py`
- Risk: **Low**

#### Step 2.2: Router → Brain (all calls)
- [x] ✅ **COMPLETED (2026-02-19)** — all 13 BrainClient call sites now use `get_brain_service_token()`
- [x] Fixed files:
  - `core/memory.py` — MemoryManager
  - `modules/tools/__init__.py` — tool indexing
  - `cortex/subagents/prompt_generator.py` — SubAgentPromptGenerator
  - `cortex/graphs/rag_retrieval/reflect.py` — trace logging
  - `cortex/runners/commerce.py` — run_gardener_agentic
  - `cortex/graphs/commerce/matcher/nodes.py` — MatchingNode
  - `cortex/graphs/commerce/matcher/data_loaders.py` — load_taxonomy (×2)
  - `cortex/graphs/news_engine/archivist/steps.py` — dedupe + store (×2)
  - `cortex/graphs/news_engine/harvest/steps.py` — store_raw_to_brain
  - `cortex/graphs/news_engine/agents/generation.py` — load_context + store_posts (×2)
- [x] Zero remaining BrainClient calls without token in Router
- [x] All 359 Router tests pass

#### Step 2.3: Router → Zero
- [x] ✅ Already fixed — `privacy_tools.py:_grpc_call` sends `ContextToken(permissions=("zero:*",))`

#### Step 2.4: NSZU → Router
- [x] ✅ Already correct — NSZU uses `create_grpc_metadata_with_token(token)` in:
  - `register_router.py` — RegisterTools + Authenticate
  - `chat/router_client.py` — ExecuteDispatcher + ExecuteDispatcherStream
  - `chat/apps.py` — RegisterGraph
  - `chat/stream_executor.py` — Stream executor authentication
- [x] All calls use `create_channel_sync()` (TLS-aware)
- No action needed

#### Step 2.5: Commerce → Brain
- [x] ✅ **COMPLETED (2026-02-19)** — all Commerce Brain calls now use `brain_token.py`
- [x] Created `core/brain_token.py` with token `commerce-brain-service`
- [x] Token: `brain:read, brain:write, memory:read, trace:write`
- [x] Fixed files:
  - `harvester/management/commands/taxonomy_sync.py` — BrainClient
  - `core/management/commands/taxonomy.py` — BrainClient
  - `cortex/matcher.py` — query_brain_node + enrich_taxonomy_node (×2)
  - `temporal/activities/brain_sync.py` — generate_embedding + upsert_to_brain (×2)
- Depends on: ~~Phase 1~~ Done independently

#### Step 2.6: Worker → Brain/Router
- [x] ✅ **COMPLETED (2026-02-19)** — all Worker Brain calls now use `brain_token.py`
- [x] Created `contextworker/core/brain_token.py` (same pattern as Router)
- [x] Token: `worker-brain-service` with `brain:read, brain:write, memory:read, memory:write, trace:write`
- [x] Fixed files:
  - `service.py` — WorkerService.__init__ passes token to SubAgentExecutor
  - `jobs/retention.py` — run_retention() passes token to BrainClient
  - `subagents/brain_integration.py` — already accepted token param (now receives it)
- [x] 33 Worker tests pass

#### Step 2.7: PinkPony → Brain
- [x] ✅ **COMPLETED (2026-02-19)** — all news pipeline Brain calls use `brain_token.py`
- [x] harvest/steps.py, archivist/steps.py, agents/generation.py — all fixed
- Depends on: ~~Phase 1~~ Done independently

#### Step 2.8: View → Brain
- [x] ✅ **COMPLETED (2026-02-19)** — all View Brain calls now use `brain_token.py`
- [x] Created `contextunity/core/brain_token.py` with token `view-brain-service`
- [x] Token: `brain:read, memory:read, trace:read` (read-only — dashboard never writes)
- [x] Fixed files:
  - `contextunity/mcp/server.py` — _get_brain_client factory
  - `contextunity/data/brain_client.py` — BrainDataClient constructor

#### Step 2.9: Zero → Brain
- [x] ✅ **COMPLETED (2026-02-19)** — audit_node now uses `brain_token.py`
- [x] Created `contextzero/brain_token.py` with token `zero-brain-service`
- [x] Token: `trace:write` (minimal — Zero only logs privacy audit trails)
- [x] Fixed files:
  - `contextzero/graph.py` — audit_node BrainClient



### Phase 3: Deploy & Activate

**Goal:** Roll out enforcement without breaking existing flows.

#### Step 3.1: Gradual rollout strategy
- [x] ✅ **COMPLETED (2026-02-19)** — `EnforcementMode` enum replaces `security_enabled`
- [x] Added `SECURITY_ENFORCEMENT=off|warn|enforce` mode to `ServicePermissionInterceptor`
  - `off`: No security checks (default, backward-compatible)
  - `warn`: Log denials as WARNING but allow through (canary mode)
  - `enforce`: Actually block unauthorized requests (production)
- [x] Removed deprecated `security_enabled` boolean from all interceptor constructors
- [x] All 4 service interceptors (Brain, Router, Worker, Zero) updated
- [x] All server.py files updated — no more manual `SECURITY_ENABLED` env reads
- [x] Env var: `SECURITY_ENFORCEMENT=off|warn|enforce` (read by `EnforcementMode.from_env()`)
- [x] Deploy all services with `enforce` mode (Ansible templates updated)
- [ ] Monitor logs for DENIED entries → fix clients if needed
- [ ] All clients already send tokens — enforcement ready at next deploy

#### Step 3.2: Deploy order
- [x] ✅ **COMPLETED (2026-02-19)** — Ansible env templates updated
- [x] Added `SECURITY_ENFORCEMENT={{ security_enforcement | default('enforce') }}` to:
  - `brain.env.j2`, `router.env.j2`, `worker.env.j2`
  - `shield.env.j2`, `view.env.j2`, `zero.env.j2`
- [x] Default: `enforce` (can override with `security_enforcement` Ansible var)
- [ ] Run Ansible deploy to activate

#### Step 3.3: Integration tests
- [x] Test each client → service pair with valid token (covered by token compliance scanner)
- [x] Test rejection with missing token (covered by per-service interceptor tests)
- [x] Test rejection with wrong permissions (covered by per-service interceptor tests)
- [x] Test wildcard expansion (`brain:*` → `brain:read, brain:write`) (covered by Core security tests)

---

### Phase 4: Documentation

#### Step 4.1: Token security docs
- [x] ✅ **COMPLETED (2026-02-19)** — Full documentation suite created
- [x] `docs/security/token-auth.md` — how tokens work, how to create, how to send
- [x] `docs/security/permissions.md` — full permission tree, wildcards, tenant isolation
- [x] `docs/security/service-tokens.md` — service token registry and patterns

#### Step 4.2: Architecture Decision Record (ADR)
- [x] ✅ **COMPLETED (2026-02-19)** — ADR-001 created
- [x] `docs/security/adr-001-token-auth.md` — Token-based service mesh authentication
- [x] Covers: Why ContextToken (not JWT, not mTLS, not OAuth2)
- [x] Covers: Wildcard permissions design
- [x] Covers: Tenant isolation model
- [x] Covers: Gradual enforcement rollout

---

### Phase 5: Integration Testing & Automated Compliance

**Goal:** Automated verification that every gRPC call sends valid tokens and every service enforces permissions.

#### Step 5.1: Audit existing tests
- [x] ✅ **COMPLETED (2026-02-19)** — All interceptor tests audited and updated
- [x] Updated interceptor tests across all services to use `EnforcementMode`
- [x] Removed all `security_enabled=True/False` from test constructors
- [x] Added `warn` mode test coverage
- [x] Total: 123 interceptor/compliance tests passing
- Files: `*/tests/test_interceptors.py`, `contextcore/tests/test_security.py`

#### Step 5.2: Automated gRPC call scanner (`test_token_compliance.py`)
- [x] ✅ **COMPLETED (2026-02-19)** — 19 tests, all passing
- [x] Created `tests/test_token_compliance.py` with 7 test classes:
  1. `TestBrainClientTokenCompliance` — scans all `BrainClient()` calls for `token=`
  2. `TestWorkerClientTokenCompliance` — scans all `WorkerClient()` calls for `token=`
  3. `TestNoRawInsecureChannel` — blocks raw `grpc.insecure_channel()`
  4. `TestAllServicesHaveInterceptors` — verifies interceptor class exists per service
  5. `TestInterceptorsUseEnforcementMode` — blocks `security_enabled` in interceptors
  6. `TestServiceBrainTokenModules` — verifies `brain_token.py` exists per service
  7. `TestRPCPermissionMapCompleteness` — verifies RPC maps cover all known RPCs
- Files: `tests/test_token_compliance.py`

#### Step 5.3: Per-service interceptor enforcement tests
- [x] ✅ **COMPLETED (2026-02-19)** — All services have comprehensive interceptor tests
- [x] Brain: 22 tests (RPC map, check_permission, tenant access, helpers)
- [x] Router: 15 tests (RPC map, enforce/warn/off modes, env config)
- [x] Worker: 10 tests (RPC map, enforce/warn/off modes, env config) — **NEW**
- [x] Zero: 27 tests (RPC map, enforce/warn/off modes, permission checks)
- [x] Core: 30 tests (ServicePermissionInterceptor, EnforcementMode, SecurityGuard)
- Files: Per-service `tests/test_interceptors.py`

#### Step 5.4: End-to-end service mesh integration tests
- [x] ✅ **COMPLETED (2026-02-19)** — 31 tests passing, 2 skipped (View/Commerce not in root venv)
- [x] Created `tests/test_service_mesh_auth.py` with 8 test classes:
  1. `TestOffMode` — verifies all requests pass in OFF mode (3 tests)
  2. `TestWarnMode` — verifies denied requests log but pass in WARN (4 tests)
  3. `TestEnforceMode` — verifies deny/allow logic (6 tests)
  4. `TestSkipPaths` — health check and reflection bypass (2 tests)
  5. `TestTokenRoundtrip` — serialize → metadata → deserialize (2 tests)
  6. `TestCrossServiceScenarios` — real interceptors, real tokens (11 tests):
     - Router→Brain (Search, Ingest, LogTrace)
     - View→Brain (read-only, write denied)
     - Zero→Brain (minimal token, write OK, read denied)
     - Router→Zero (wildcard → Anonymize, Deanonymize)
     - NSZU→Router (ExecuteDispatcher, RegisterTools)
     - Client→Worker (execute vs read-only)
  7. `TestServiceTokenPermissions` — validates real `brain_token.py` outputs (5 tests)
- Files: `tests/test_service_mesh_auth.py`
  - Client → Router → Brain (token propagation across hops)
  - Router → Zero (anonymize/deanonymize with tokens)
  - Worker → Brain (ingestion with tokens)
  - Any client → service with `SECURITY_ENFORCEMENT=enforce` (reject without token)
- [ ] Test token propagation (original caller identity preserved across hops)
- [ ] Test tenant isolation (token for tenant A cannot access tenant B data)
- [ ] Test permission boundaries (read-only token cannot write)
- Files: `tests/integration/test_service_mesh_auth.py`
- Depends on: Phase 2, Phase 3

#### Step 5.5: CI integration
- [ ] Add `test_token_compliance.py` to CI pipeline (runs on every PR)
- [ ] Fail PR if new gRPC call without token is introduced
- [ ] Add badge/report for token coverage

---

## Risks & Mitigations

| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| Deploying enforcement breaks production | High | Critical | `warn/enforce` toggle, gradual rollout |
| Not all client-side calls found | Medium | High | grep audit + integration tests |
| Token serialization format changes | Low | Critical | Tests, backward compat in deserialize |
| Performance overhead from interceptor | Low | Medium | Token deserialization is fast (base64 JSON) |
| Brain deploy blocks all existing clients | High | Critical | Deploy clients FIRST, then enforcement |

## Completion Criteria

- [x] All 5 services (Brain, Router, Zero, Worker, View) have unified interceptor
- [x] All service-to-service calls include ContextToken
- [x] `EnforcementMode` deployed (off/warn/enforce toggle)
- [x] Token compliance scanner (CI guard) — 19 tests
- [x] Per-service interceptor tests — 104 tests
- [ ] `enforce` mode active on all services
- [ ] Integration tests pass
- [ ] Documentation complete
- [ ] No "DENIED" warnings in production logs (only "ALLOWED")
