---
name: security_model
description: ContextUnity security model — token permissions, Three-Layer enforcement, SECURITY_ENFORCEMENT modes, and project compliance checklist. Use when implementing security features or auditing project integrations.
---

# ContextUnity Security Model

## When to Use This Skill

- Adding auth to a new service or project
- Debugging `PermissionError` / `PERMISSION_DENIED` gRPC errors
- Auditing token permissions for correctness
- Checking if a project is ready for `SECURITY_ENFORCEMENT=enforce`
- Understanding the difference between service tokens and user tokens

---

## Architecture: Defense in Depth

```
Layer 5: DATABASE ───── PostgreSQL RLS (app.current_tenant per-query)
Layer 4: STORAGE ────── tenant_connection() context manager (fail-closed)
Layer 3: TOOL ──────── SecureTool.bound_tenant + required_permission
Layer 2: SERVICE ────── ServicePermissionInterceptor (gRPC boundary)
Layer 1: REGISTRATION ─ Three-Layer project ownership (token + granular perm + Redis)
```

Each layer operates **independently**. Bypassing one does NOT bypass the others.

---

## Token Basics

```python
from contextcore.tokens import ContextToken

# Service token (machine-to-machine, no expiry)
token = ContextToken(
    token_id="my-service",
    permissions=("dispatcher:execute", "tool:execute_my_sql", "brain:read"),
    allowed_tenants=("my_tenant",),  # Empty = admin (all tenants)
)

# User token (human, short TTL)
from contextcore.tokens import TokenBuilder
builder = TokenBuilder(enabled=True)
token = builder.mint_root(
    user_ctx={"user_id": "u-001"},
    permissions=["brain:read"],
    ttl_s=3600,
    allowed_tenants=["my_tenant"],
    user_id="u-001",
    agent_id="my-agent",
)
```

### Canonical Permissions

| Permission | Who uses it | Grants |
|-----------|-------------|--------|
| `dispatcher:execute` | Project → Router | Call `ExecuteDispatcher` RPC |
| `tools:register:{project_id}` | Project → Router startup | Register tools for THIS project |
| `tools:register` | Admin only | Register tools for ANY project |
| `tool:execute_my_sql` | Project dispatch token | Execute specific tool by name |
| `tool:*` | ⚠️ Avoid in prod | All tools (logs warning) |
| `brain:read` | Any service reading Brain | Read knowledge/traces |
| `brain:write` | Any service writing Brain | Write knowledge/traces |
| `memory:read/write` | Router, Worker | Episodic memory operations |
| `trace:write` | Any service | Write agent traces |
| `stream:executor` | Project stream token | Open ToolExecutorStream |
| `admin:all` | Dashboard only | Bypasses ALL checks (god-mode) |
| `tools:register:nszu` | NSZU specifically | NSZU project registration |

---

## Security Enforcement Modes

Controlled by `SECURITY_ENFORCEMENT` env var (all services):

```bash
# In *.env.j2 (Ansible):
SECURITY_ENFORCEMENT=warn      # Log violations but don't block (staging/first deploy)
SECURITY_ENFORCEMENT=enforce   # Block all violations (production)
SECURITY_ENFORCEMENT=disabled  # No checks — dev only, logs CRITICAL warning
```

**Current state (2026-02-19):** `warn` in all Ansible templates.
**Target:** `enforce` after full audit + all projects updated to specific permissions.

```python
# contextcore/config.py — reads from env
class SharedSecurityConfig(BaseSettings):
    security_enforcement: str = Field(default="warn", env="SECURITY_ENFORCEMENT")
    # warn → log PermissionError but allow through
    # enforce → raise PermissionError immediately
    # disabled → skip all checks (logs CRITICAL)
```

---

## Project Integration: Security Checklist

### ✅ Registration Token (apps.py)

```python
token = ContextToken(
    token_id=f"{PROJECT_ID}-service",
    permissions=(f"tools:register:{PROJECT_ID}",),  # ✅ Tenant-specific
    allowed_tenants=(PROJECT_ID,),                   # ✅ Layer A
)
# ❌ WRONG: permissions=("tools:register",)  — too broad
# ❌ WRONG: missing allowed_tenants → Layer A fails
```

### ✅ Stream Token (stream_executor.py)

```python
token = ContextToken(
    token_id=f"{PROJECT_ID}-stream",
    permissions=(
        f"tool:execute_{PROJECT_ID}_sql",   # ✅ Specific tool
        "stream:executor",                   # ✅ Bidi stream permission
    ),
    allowed_tenants=(PROJECT_ID,),
)
# After registration: Router returns stream_secret
# stream_executor must use it in the "ready" handshake
```

### ✅ Dispatch Token (views.py)

```python
token = ContextToken(
    token_id=f"{PROJECT_ID}-service",
    permissions=(
        "dispatcher:execute",
        f"tool:execute_{PROJECT_ID}_sql",  # ✅ Specific, not tool:*
        "brain:read",
    ),
    allowed_tenants=(PROJECT_ID,),
)
# ❌ WRONG: "tool:*" — logs warning in warn mode, blocked in enforce mode
# ❌ WRONG: missing dispatcher:execute → PERMISSION_DENIED on ExecuteDispatcher
```

### ✅ Channel Creation

```python
# ✅ CORRECT — TLS-aware
from contextcore.grpc_utils import create_channel_sync
channel = create_channel_sync(router_url)  # Uses GRPC_TLS_ENABLED env var

# ❌ WRONG — bypasses TLS config
channel = grpc.insecure_channel(router_url)
```

---

## NSZU: Current Compliance Status

| Component | File | Permission | Status |
|-----------|------|-----------|--------|
| Registration | `chat/apps.py` | `tools:register:nszu` | ✅ Correct |
| Stream | `register_router.py` | `tools:register:nszu` | ✅ Correct |
| Stream executor | `chat/stream_executor.py` | `tool:execute_medical_sql` + `stream:executor` | ✅ Correct |
| Dispatch | `chat/router_client.py L57` | `tool:execute_medical_sql` | ✅ Fixed (was `tool:*`) |
| Dispatch | `chat/router_client.py L151` | `tool:execute_medical_sql` | ✅ Fixed (was `tool:*`) |
| SQL validation | `chat/tools.py` | quote-aware, forbidden funcs, LIMIT | ✅ Correct |
| DB user | `settings.py` | Default Django connection | ⚠️ No read-only user yet |

---

## Tool Security: Preventing Tenant Forgery

When writing tools (especially those handling memory, state, or sensitive external APIs), **never trust `tenant_id`, `user_id`, or `permissions` arguments provided by the LLM.** The LLM can easily be manipulated via prompt injection to provide a different `tenant_id`.

**Rules for Secure Tools ("Secure by Default"):**
1. **Never manually call `get_current_access_token()` inside the tool to enforce permissions or tenant isolation.** The `SecureTool` wrapper at the system level automatically extracts the authoritative `tenant_id`, `user_id`, `permissions`, and `token_id` from the active access token and overwrites any LLM-provided kwargs with those verified values.
2. **Accept `tenant_id` as an argument:** Your tool should accept `tenant_id` (and other context vars) in its signature. `SecureTool` will inject the correct value before execution.
3. **Fail closed on ImportError:** Never wrap security or context imports in `try/except ImportError: pass`. If a security module is missing, the system must loudly crash (`Fail Fast / Loud`) rather than failing open. (e.g., `raise PermissionError` instead).

### ✅ Secure Tool Pattern

```python
from langchain_core.tools import tool

@tool
async def my_secure_tool(data: str, tenant_id: str = "default") -> dict:
    # 1. NO manual token checking!
    # The SecureTool wrapper has ALREADY verified the user and injected 
    # the authoritative `tenant_id` into the arguments, overwriting 
    # whatever the LLM requested.
    
    # 2. Proceed securely with the guaranteed-safe tenant_id
    return db.save(data, tenant_id=tenant_id)
```

### ❌ Vulnerable Tool Patterns (DO NOT USE)

```python
# 1. Manual check duplication (Antipattern)
@tool
async def redundant_tool(data: str, tenant_id: str) -> dict:
    # WRONG: Do not do this. SecureTool already does it!
    from contextrouter.cortex.runtime_context import get_current_access_token
    token = get_current_access_token()
    if not token.can_access_tenant(tenant_id):
        return {"error": "..."}
    return db.save(data, tenant_id=tenant_id)

# 2. Silent bypass of security features
# WRONG: NEVER fail open if security libraries are missing
try:
    from contextcore.permissions import has_tool_access
except ImportError:
    pass # CRITICAL VULNERABILITY: Silent Security Bypass
```

### SQL Sandboxing
When creating SQL tools, always use `validate_sql` from `contextrouter.modules.tools.sql` to prevent Sandbox Escapes. It checks for blocklisted keywords (`INSERT`, `INTO`, `DROP`) and dangerous PostgreSQL functions (`pg_read_file`, `dblink`, etc.).

---

## Service Tokens Reference

Each service has a canonical token in its `core/brain_token.py` or equivalent:

| Service | Token ID | Key Permissions |
|---------|----------|----------------|
| ContextRouter | `router-brain-service` | `brain:read, brain:write, memory:read, memory:write, trace:write` |
| ContextView | `view-brain-service` | `brain:read, memory:read, trace:read` |
| ContextCommerce | `commerce-brain-service` | `brain:read, brain:write` |
| ContextWorker | `worker-brain-service` | `brain:read, brain:write, trace:write` |
| NSZU dispatch | `nszu-service` | `dispatcher:execute, tool:execute_medical_sql, brain:read` |
| NSZU registration | `nszu-service` | `tools:register:nszu` |

---

## Debugging Permission Errors

```bash
# gRPC PERMISSION_DENIED from Router:
# Check: does the token have dispatcher:execute?
# Check: does the token have tool:{name} (or tool:*)?
# Check: is allowed_tenants set correctly?

# gRPC PERMISSION_DENIED during tool call:
# Check: SecureTool.required_permission = "tool:{name}"
# Check: token.has_permission("tool:{name}") must be True
# Check: token.allowed_tenants contains tool's bound_tenant

# PermissionError at registration:
# Layer A: project_id ∈ token.allowed_tenants? 
# Layer B: has_registration_access(perms, project_id)?
# Layer C: Redis registry — is there already an owner?

# Check current SECURITY_ENFORCEMENT level:
grep -r "SECURITY_ENFORCEMENT" infrastructure/ansible/
# Should all be "warn" until full audit complete
```

---

## GAPs Remaining (2026-02-19)

| # | GAP | Service | Priority |
|---|-----|---------|---------|
| GAP-2 | `admin_client.py` sends no token | ContextView | ⚠️ Open |
| GAP-3 | Router has no gRPC interceptor (only validate_dispatcher_access) | Router | ⚠️ Open |
| GAP-4 | Worker→Brain/Router send no token | Worker | ⚠️ Open |
| GAP-5 | NSZU read-only DB user not configured | NSZU | ⚠️ Open |

See: `plans/token-enforcement-plan.md` for full tracking.
See: `plans/security/SECURITY_MITIGATION_MASTER_PLAN.md` for risk mitigation.

---

## Key Files

| File | Purpose |
|------|--------|
| `contextcore/tokens.py` | ContextToken, TokenBuilder |
| `contextcore/permissions/access.py` | `has_tool_access()`, `has_registration_access()`, `has_graph_access()`, `check_tool_scope()` |
| `contextcore/permissions/policy.py` | `ToolRisk`, `ToolScope`, `ToolPolicy` constants |
| `contextcore/permissions/constants.py` | `Permissions` class — canonical permission string builder |
| `contextcore/token_utils.py` | `serialize_token`, `parse_token_string`, `create_grpc_metadata_with_token` |
| `contextcore/security/interceptors.py` | `ServicePermissionInterceptor`, `BrainPermissionInterceptor`, `EnforcementMode` |
| `contextcore/security/guard.py` | `SecurityConfig`, `SecurityGuard`, `GuardResult` |
| `contextcore/grpc_utils.py` | `create_channel()`, `create_channel_sync()` — TLS-aware |
| `contextrouter/modules/tools/secure.py` | `SecureTool` — tool-level enforcement |
| `contextrouter/service/mixins/registration.py` | Three-Layer `RegisterTools` |
| `contextrouter/service/security.py` | `validate_dispatcher_access()` |
| `contextshield/signing/ed25519.py` | `Ed25519Backend` — production signing |
| `docs/security_architecture.md` | Full security architecture reference |
| `docs/security/adr-001-token-auth.md` | Token auth ADR (design decisions) |
| `plans/security/SECURITY_MITIGATION_MASTER_PLAN.md` | Risk mitigation master plan |
