# Token Enforcement & Unified Auth — Plan

**Date:** 2026-02-17
**Status:** 📋 Planning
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
| **Brain** | `BrainPermissionInterceptor` | `SECURITY_ENABLED=true` | ✅ Fixed locally (not deployed) | ⚠️ Will block all clients |
| **Zero** | `ZeroPermissionInterceptor` | `SECURITY_ENABLED=true` | ✅ Fixed + deployed | ✅ Working |
| **Router** | ❌ None | N/A | N/A | 🔴 No auth at all |
| **Worker** | ❌ None | N/A | N/A | 🔴 No auth at all |
| **ContextCore** | `TokenValidationInterceptor` | — | Yes (generic) | 🟡 Exists, unused |

### Client-Side Token Sending

| Client → Service | Sends Token? | Permission | Status |
|-----------------|-------------|------------|--------|
| Router → Zero | ✅ Just fixed | `zero:*` | ✅ Working |
| Router → Brain (trace) | ❌ No | `trace:write` | 🔴 Will break |
| Router → Brain (search) | ❌ No | `brain:read` | 🔴 Will break |
| Router → Brain (memory) | ❌ No | `memory:*` | 🔴 Will break |
| NSZU → Router | ❌ No | `agent:execute` | 🔴 No enforcement |
| Commerce → Brain | ❌ No | `brain:write` | 🔴 Will break |
| Worker → Brain | ❌ No | `brain:write` | 🔴 Will break |
| Worker → Router | ❌ No | `agent:execute` | 🔴 No enforcement |
| PinkPony → Brain | ❌ No | `brain:write` | 🔴 Will break |
| BrainClient SDK | ✅ Has token field | Configurable | 🟡 Exists, rarely used |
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
- [ ] Refactor common interceptor logic from Brain/Zero into contextcore
- [ ] Single generic `ServicePermissionInterceptor(rpc_map, security_enabled)`
- [ ] Standard flow: extract token → deserialize → check permissions → allow/deny
- [ ] Standard error codes: `UNAUTHENTICATED` (no/invalid token), `PERMISSION_DENIED` (wrong perms)
- [ ] Standard logging: `ALLOWED/DENIED service:rpc token_id=X`
- Files: `contextcore/security.py` (extend `TokenValidationInterceptor`)
- Risk: **Medium** — must maintain backward compat with existing Brain/Zero interceptors

#### Step 1.2: Migrate Brain to use unified interceptor
- [ ] Replace `BrainPermissionInterceptor` with `ServicePermissionInterceptor`
- [ ] Keep `RPC_PERMISSION_MAP` in Brain (service-specific)
- [ ] Test with existing test_interceptors.py
- Files: `contextbrain/service/interceptors.py`, `contextbrain/service/server.py`
- Depends on: Step 1.1

#### Step 1.3: Migrate Zero to use unified interceptor
- [ ] Replace `ZeroPermissionInterceptor` with `ServicePermissionInterceptor`
- [ ] Keep `RPC_PERMISSION_MAP` in Zero (service-specific)
- Files: `contextzero/service/interceptors.py`, `contextzero/service/__init__.py`
- Depends on: Step 1.1

#### Step 1.4: Add interceptor to Router
- [ ] Define Router `RPC_PERMISSION_MAP` (`ExecuteAgent → agent:execute`, etc.)
- [ ] Wire `ServicePermissionInterceptor` into Router gRPC server
- [ ] Add `SECURITY_ENABLED` env var to Router config
- Files: `contextrouter/cortex/services/dispatcher.py`, router config
- Depends on: Step 1.1

#### Step 1.5: Add interceptor to Worker
- [ ] Define Worker `RPC_PERMISSION_MAP`
- [ ] Wire interceptor into Worker gRPC server (if exists)
- Depends on: Step 1.1

---

### Phase 2: Unify Client Token Sending

**Goal:** Every gRPC client automatically attaches ContextToken.

#### Step 2.1: Define service-level tokens
- [ ] Each service has a default service token (e.g. `router-service` with `brain:*, zero:*, trace:*`)
- [ ] Tokens defined in service config / env vars
- [ ] Document token permissions per service in `docs/tokens.md`
- Files: Config files, env templates
- Risk: **Low**

#### Step 2.2: Router → Brain (all calls)
- [ ] Router tools (`brain_trace_tools`, `brain_memory_tools`, RAG pipeline) must send token
- [ ] Use `BrainClient` SDK with proper token (already supports it)
- [ ] Token: `permissions=("brain:*, memory:*, trace:*")`
- Files: All Router modules that call Brain gRPC
- Depends on: Phase 1 (at least Step 1.2)

#### Step 2.3: Router → Zero
- [x] ✅ Already fixed — `privacy_tools.py:_grpc_call` sends `ContextToken(permissions=("zero:*",))`

#### Step 2.4: NSZU → Router
- [ ] NSZU `chat/agent.py:_sql_executor` already creates ContextToken — verify it's actually sent
- [ ] NSZU `apps.py` graph registration — add token
- Files: `nszu/src/chat/agent.py`, `nszu/src/apps.py`
- Depends on: Step 1.4

#### Step 2.5: Commerce → Brain
- [ ] Harvester/Gardener calls to Brain — add token
- [ ] Token: `permissions=("brain:write", "brain:read")`
- Depends on: Phase 1

#### Step 2.6: Worker → Brain/Router  
- [ ] Temporal workflows calling Brain/Router — add token
- [ ] Use SDK clients with proper tokens
- Depends on: Phase 1

#### Step 2.7: PinkPony → Brain
- [ ] News pipeline Brain calls — add token
- Depends on: Phase 1

---

### Phase 3: Deploy & Activate

**Goal:** Roll out enforcement without breaking existing flows.

#### Step 3.1: Gradual rollout strategy
- [ ] Add `SECURITY_ENFORCEMENT=warn|enforce` mode to interceptor
  - `warn`: Log denials but allow through (current broken behavior, but with proper logging)
  - `enforce`: Actually block unauthorized requests
- [ ] Deploy all services with `warn` mode first
- [ ] Monitor logs for DENIED entries → fix clients
- [ ] Switch to `enforce` once all clients send tokens
- Risk: **Critical** — wrong order will break production

#### Step 3.2: Deploy order
1. Deploy ContextCore (new unified interceptor)
2. Deploy all clients with tokens (Router, NSZU, Commerce, Worker, PinkPony)
3. Deploy all servers with `warn` mode
4. Monitor logs for 24h
5. Switch to `enforce` mode

#### Step 3.3: Integration tests
- [ ] Test each client → service pair with valid token
- [ ] Test rejection with missing token
- [ ] Test rejection with wrong permissions
- [ ] Test wildcard expansion (`brain:*` → `brain:read, brain:write`)

---

### Phase 4: Documentation

#### Step 4.1: Token security docs
- [ ] `docs/security/token-auth.md` — how tokens work, how to create, how to send
- [ ] `docs/security/permissions.md` — full permission tree, what grants what
- [ ] `docs/security/service-tokens.md` — which service needs which permissions
- [ ] Update service READMEs with token requirements

#### Step 4.2: Architecture Decision Record (ADR)
- [ ] ADR: Token-based service mesh authentication
- [ ] Why ContextToken (not JWT, not mTLS certificates)
- [ ] Wildcard permissions design
- [ ] Tenant isolation model

---

### Phase 5: Integration Testing & Automated Compliance

**Goal:** Automated verification that every gRPC call sends valid tokens and every service enforces permissions.

#### Step 5.1: Audit existing tests
- [ ] Review existing interceptor tests:
  - `contextzero/tests/test_interceptors.py` — update for new enforcement behavior
  - `contextcore/tests/test_security.py` — verify `TokenValidationInterceptor` tests
- [ ] Identify stale/outdated tests that assume no-auth passthrough
- [ ] Remove or update tests that rely on unauthenticated calls succeeding
- Files: All `tests/test_interceptor*` files across services
- Risk: **Medium** — may find tests that depend on broken behavior

#### Step 5.2: Automated gRPC call scanner (`test_token_compliance.py`)
- [ ] Create architecture conformance test that scans all services for gRPC calls
- [ ] Scanner logic:
  1. Scan all `.py` files for `stub.*Method(` patterns (gRPC client calls)
  2. For each call, verify `metadata=` parameter is present
  3. For each `metadata=`, verify it uses `create_grpc_metadata_with_token`
  4. Report unprotected calls as test failures
- [ ] Additional checks:
  - Scan for raw `grpc.insecure_channel` (should use `create_channel_sync/async`)
  - Scan for `stub = ...Stub(channel)` without `TokenMetadataInterceptor`
  - Scan for hardcoded tokens (should come from config/env)
- Files: `tests/test_architecture_conformance.py` (extend existing) or `tests/test_token_compliance.py`
- Risk: **Low** — read-only static analysis

#### Step 5.3: Per-service interceptor enforcement tests
- [ ] **Brain interceptor tests:**
  - Test: `Anonymize` without token → `UNAUTHENTICATED`
  - Test: `Anonymize` with wrong permission → `PERMISSION_DENIED`
  - Test: `Anonymize` with valid `zero:anonymize` → passes
  - Test: wildcard `zero:*` → passes for all Zero RPCs
  - Test: expired/malformed token → `UNAUTHENTICATED`
- [ ] **Zero interceptor tests** (same pattern as Brain)
- [ ] **Router interceptor tests** (once Step 1.4 is done)
- [ ] **Generic interceptor tests** (for `ServicePermissionInterceptor` in ContextCore)
  - Test all gRPC status codes
  - Test `warn` vs `enforce` mode
  - Test health check / reflection skip
- Files: Per-service `tests/test_interceptors.py`
- Depends on: Phase 1

#### Step 5.4: End-to-end service mesh integration tests
- [ ] Full pipeline tests with real gRPC (project-agnostic):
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

- [ ] All 5 services (Brain, Router, Zero, Worker, View) have unified interceptor
- [ ] All service-to-service calls include ContextToken
- [ ] `enforce` mode active on all services
- [ ] Integration tests pass
- [ ] Documentation complete
- [ ] No "DENIED" warnings in production logs (only "ALLOWED")
