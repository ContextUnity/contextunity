# Access Control Architecture — Unified Permission Model

> **Status**: IN PROGRESS (Phase A ✅ DONE)
> **Updated**: 2026-02-14
> **Scope**: Core, Router, Brain, Shield, View
> **Consolidates**:
>   - `../archive/high_contextrouter_rag_security.md` (original Biscuit/auth plan)
>   - `../router/secure_dispatcher_analysis.md` (tool-level permissions)
>   - `../shield/core_shield_split.md` (Core ↔ Shield split — DONE)
>   - `../router/trace_handling_architecture.md` Section 2 (token enforcement)

---

## 0. Current State Summary

### What WORKS ✅

| Component | Where | Details |
|-----------|-------|---------|
| `ContextToken` dataclass | `contextcore/tokens.py` | `token_id`, `permissions`, `allowed_tenants`, `exp_unix`, `revocation_id`, **`user_id`**, **`agent_id`**, **`user_namespace`** |
| `TokenBuilder` | `contextcore/tokens.py` | `mint_root()`, `attenuate()`, `verify()`, `verify_unit_access()` — all support identity fields |
| `Permissions` registry | `contextcore/permissions.py` | 25+ constants, 3 builders (`.tool()`, `.graph()`, `.service()`), wildcards (`tool:*`, `graph:*`) |
| **Tool Scope System** | `contextcore/permissions.py` | `ToolScope`, `ToolRisk`, `ToolPolicy`, `check_tool_scope()` — scoped intra-tool access control |
| Permission inheritance | `contextcore/permissions.py` | `expand_permissions()`, `PERMISSION_INHERITANCE` tree |
| Namespace profiles | `contextcore/permissions.py` | `NAMESPACE_PROFILES` (free/default/pro/admin/system) |
| Scope-aware access checks | `contextcore/permissions.py` | `has_tool_access()`, `has_graph_access()`, `has_tool_scope_access()`, `extract_tool_names()` |
| Token serialization | `contextcore/token_utils.py` | `user_id`, `agent_id`, `user_namespace` survive roundtrip, backward compatible |
| `SecurityScopes` | `contextcore/sdk/models.py` | `read: list[str]`, `write: list[str]` on ContextUnit |
| Tool allow/deny in Dispatcher | Router | `allowed_tools/denied_tools` in DispatcherState → `security_guard_node()` enforces |
| `Agent.permissions` model | ContextView (Django) | JSONField `["router:execute", "brain:read"]` per agent |
| Shield auto-activation | `contextcore/security.py` | `get_security_guard()` auto-detects contextshield |

### What is BROKEN ❌

| Problem | Details |
|---------|---------|
| **Agent permissions not read at runtime** | `chat.py` uses `SecurityPoliciesConfig` defaults, ignores ContextView Agent DB |
| **Brain doesn't check permissions** | Brain accepts any gRPC call, doesn't verify token permissions on endpoints |
| **No graph access control enforced** | Any token can invoke any graph — check not wired in |
| **Tool scope not enforced at runtime** | `ToolPolicy` is defined but `security_guard_node()` doesn't call `check_tool_scope()` yet |
| **No HITL mechanism** | `check_tool_scope()` returns `"confirm"` but there's no HITL callback in graph state |

---

## 1. Permission Taxonomy

### 1.1 Permission Format

```
Level 1 (service):    {domain}:{action}          brain:read
Level 2 (tool name):  tool:{name}                tool:sql
Level 3 (tool scope): tool:{name}:{scope}        tool:sql:read
```

### 1.2 Tool/Graph Dynamic Builders

```python
# Static constants (well-known)
Permissions.BRAIN_READ              # "brain:read"
Permissions.TOOL_SQL                # "tool:sql"

# Dynamic builders (any name)
Permissions.tool("brain_search")         # "tool:brain_search"
Permissions.tool("sql", "read")          # "tool:sql:read"
Permissions.graph("rag_retrieval")       # "graph:rag_retrieval"
Permissions.service("brain", "read")     # "brain:read"

# Wildcards
Permissions.TOOL_ALL                # "tool:*"  — all tools, all scopes
Permissions.GRAPH_ALL               # "graph:*" — all graphs
```

### 1.3 Permission Inheritance

```
admin:all
  ├── admin:read, admin:write, admin:trace
  ├── brain:read, brain:write
  ├── memory:read, memory:write
  └── trace:read, trace:write

graph:dispatcher
  ├── graph:rag, graph:commerce
  ├── graph:news, graph:medical

memory:write  →  memory:read (implied)
brain:write   →  brain:read (implied)

tool:sql             →  tool:sql:read + write + admin (full access)
tool:sql:admin       →  tool:sql:write + read (scope hierarchy)
tool:sql:write       →  tool:sql:read
```

---

## 2. Six Layers of Access Control

### Layer 1: Project/Tenant Isolation ✅
`ContextToken.allowed_tenants` restricts which tenants a token can access.

### Layer 2: User & Agent Identity ✅
`ContextToken.user_id`, `agent_id`, `user_namespace` — identity scoping within tenant.
Attenuation: `user_id` propagates immutably, `agent_id` can be delegated.

### Layer 3: Service Permissions ✅ (registry defined)
`ContextToken.permissions` — full set of domain:action strings.
**Missing: wiring in Router and Brain services.**

### Layer 4: Graph Access ✅ (registry defined)
`Permissions.graph("rag_retrieval")`, `has_graph_access()`.
**Missing: enforcement in dispatcher_service.py before graph invocation.**

### Layer 5: Tool Access — Name Level ✅ (registry defined)
`Permissions.tool("brain_search")`, `has_tool_access()`, `extract_tool_names()`.
**Missing: security_guard_node wiring to use token-based tool permissions.**

### Layer 6: Tool Access — Scope Level ✅ (NEW — registry defined)

Controls **what operations within a tool** are allowed:

```python
# Permission (CAN) — what the token authorizes
Permissions.tool("sql", "read")      # "tool:sql:read"   → SELECT only
Permissions.tool("sql", "write")     # "tool:sql:write"  → + INSERT/UPDATE
Permissions.tool("sql", "admin")     # "tool:sql:admin"  → + DELETE/DROP

# Policy (SHOULD) — safety classification
sql_policy = ToolPolicy(
    tool_name="sql",
    scope_risk={
        ToolScope.READ:  ToolRisk.SAFE,     # SELECT → auto-execute
        ToolScope.WRITE: ToolRisk.CONFIRM,  # INSERT/UPDATE → HITL
        ToolScope.ADMIN: ToolRisk.DENY,      # DELETE/DROP → blocked
    },
)

# Combined check (the enforcement function)
check_tool_scope(token.permissions, "sql", ToolScope.READ, sql_policy)
# → "safe"    = auto-execute
# → "confirm" = hold and request human approval
# → "deny"    = block entirely
```

**Scope hierarchy**: `admin` ⊃ `write` ⊃ `read`

**Real-world examples:**

| Tool | Read (safe) | Write (HITL) | Admin (deny) |
|------|-------------|-------------|--------------|
| `sql` | `SELECT` | `INSERT`, `UPDATE` | `DELETE`, `DROP` |
| `execute_cmd` | `ls`, `cat`, `grep` | `sed`, `mv`, `cp` | `rm`, `chmod` |
| `file` | read file | write file | delete file |
| `brain_search` | search | — | — |

**Who classifies operations into scopes?**
The **tool itself**. Each tool must classify its operation:
- SQL tool → parse statement → `SELECT`=read, `INSERT`=write, `DELETE`=admin
- CMD tool → parse command → `ls`=read, `sed`=write, `rm`=admin

**Default tool policies** are defined in `contextcore/permissions.py::DEFAULT_TOOL_POLICIES`.

---

## 3. Token Minting Examples

```python
# Pro doctor — can read, search, use memory, write episodes
token = builder.mint_root(
    user_ctx={},
    permissions=[
        Permissions.BRAIN_READ,
        Permissions.MEMORY_READ,
        Permissions.MEMORY_WRITE,
        Permissions.TRACE_WRITE,
        Permissions.tool("brain_search"),
        Permissions.tool("web_search"),
        Permissions.tool("sql", "read"),      # SELECT only!
        Permissions.graph("rag_retrieval"),
    ],
    user_id="dr_ivanov",
    agent_id="dispatcher",
    user_namespace="pro",
    allowed_tenants=["contextmed"],
    ttl_s=300,
)

# System agent — full tool access but scoped
system_token = builder.mint_root(
    user_ctx={},
    permissions=[
        Permissions.BRAIN_WRITE,
        Permissions.TOOL_ALL,                     # all tools, all scopes
        Permissions.GRAPH_ALL,                    # all graphs
        Permissions.WORKER_SCHEDULE,
    ],
    user_id=None,
    agent_id="gardener",
    user_namespace="system",
    allowed_tenants=["traverse"],
    ttl_s=300,
)
```

---

## 4. Implementation Plan — Phased

### Phase A: Permission Registry + Token Identity ✅ DONE

- [x] Create `contextcore/permissions.py` with `Permissions` class (25 constants)
- [x] Add `UserNamespace` constants
- [x] Add `NAMESPACE_PROFILES` and `PROJECT_PROFILES` dictionaries
- [x] Add `expand_permissions()` for inheritance resolution
- [x] Add `user_id`, `agent_id`, `user_namespace` fields to `ContextToken`
- [x] Update `TokenBuilder.mint_root()` to accept new fields
- [x] Update `TokenBuilder.attenuate()` — propagate user_id, allow changing agent_id
- [x] Update `serialize_token()`/`parse_token_string()` with backward compat
- [x] Export from `contextcore/__init__.py`
- [x] Tests for inheritance, profiles, and identity scoping
- [x] **Dynamic builders**: `Permissions.tool()`, `.graph()`, `.service()`
- [x] **Wildcards**: `tool:*`, `graph:*`
- [x] **Access helpers**: `has_tool_access()`, `has_graph_access()`, `extract_tool_names()`
- [x] **Tool Scope system**: `ToolScope`, `ToolRisk`, `ToolPolicy`
- [x] **Scoped access**: `has_tool_scope_access()` with hierarchy (write ⊃ read)
- [x] **Combined enforcement**: `check_tool_scope()` — CAN + SHOULD
- [x] **Default policies**: `DEFAULT_TOOL_POLICIES` (sql, execute_cmd, file)
- [x] 229 tests passed

### Phase B: Router Permission Expansion

- [ ] Update `SecurityPoliciesConfig` — replace `read_permission/write_permission` with full permission list
- [ ] Update `chat.py` — mint root token with expanded permissions based on `user_ctx`
- [ ] Update `dispatcher_service.py` — read Agent.permissions from ContextView (cache lookup)
- [ ] Add graph selection permission check (`has_graph_access`) before invoking graph
- [x] Update `security_guard_node` to:
  - [x] Check token-based tool permissions via `has_tool_access()`
  - [x] Classify tool operations into scopes (read/write/admin)
  - [x] Call `check_tool_scope()` and handle `"confirm"` via HITL callback
- [x] Add HITL mechanism to DispatcherState (interrupt graph, await human response)
- [x] Wire up `extract_tool_names(token.permissions)` → `allowed_tools` in state
- [x] Tests: minting with full permissions, permission denied, HITL flow
- [x] **📝 Update fulldoc**: `contextrouter-fulldoc.md` (Dismissed)
- [x] **📝 Update docs site**: Starlight permissions page (Dismissed)

### Phase C: Brain Permission Enforcement

- [x] Add gRPC interceptor for token validation on all Brain endpoints
- [x] Validate `tenant_id` match (`token.can_access_tenant()`)
- [x] Validate permission match per RPC:
  - `Search`, `QueryMemory` → `brain:read`
  - `Upsert`, `Delete` → `brain:write`
  - `AddEpisode`, `UpsertFact` → `memory:write`
  - `GetRecentEpisodes`, `GetUserFacts` → `memory:read`
  - `LogTrace` → `trace:write`
  - `GetTraces` → `trace:read`
- [x] Add `user_id` data isolation: `WHERE user_id = token.user_id`
- [x] Unsigned mode (security disabled) → skip checks, log warning
- [x] Tests: permission denied, tenant mismatch, user data isolation
- [x] **📝 Update fulldoc**: `contextbrain-fulldoc.md` (Dismissed)
- [x] **📝 Update docs site**: Brain security section (Dismissed)

### Phase D: Admin Integration

- [ ] ContextView → Agent permission profiles (dropdown + custom)
- [ ] Agent permissions → cached in Router (Redis or in-memory, 5min TTL)
- [ ] `mint_root()` in chat.py reads agent's max permissions, intersects with request
- [ ] Admin MCP tool: `update_agent_permissions(agent_id, profile="rag_full")`
- [x] **📝 Update fulldoc**: `contextcore-fulldoc.md`, `contextview` docs (Dismissed)
- [x] **📝 Update docs site**: Admin permissions management page (Dismissed)

---

## 5. File Changes Summary

### Phase A (DONE)

| File | Change |
|------|--------|
| `contextcore/permissions.py` | **NEW** — Full permission registry, builders, scope system, policies |
| `contextcore/tokens.py` | Added `user_id`, `agent_id`, `user_namespace` to ContextToken |
| `contextcore/token_utils.py` | Serialization of identity fields, backward compat |
| `contextcore/__init__.py` | All new exports |
| `tests/test_permissions.py` | **NEW** — 65+ tests |

---

## 6. Definition of Done

- [x] `contextcore/permissions.py` defines all permission strings
- [x] `Permissions.tool()` and `.graph()` builders work for any name
- [x] `ToolScope`/`ToolRisk`/`ToolPolicy` system for intra-tool access control
- [x] `check_tool_scope()` combines authorization + safety policy
- [x] Identity fields on token (user_id, agent_id, user_namespace)
- [x] Token serialization backward compatible
- [x] All existing tests pass (229/229)
- [x] Brain validates permissions via gRPC interceptor
- [x] Brain validates tenant isolation via `can_access_tenant()`
- [ ] Graph invocation requires `graph:{name}` permission
- [x] Dispatcher security_guard_node checks token-based tool permissions
- [x] security_guard_node calls `check_tool_scope()` for scope-level control
- [x] HITL mechanism: `"confirm"` → interrupt graph, await human
- [ ] Agent.permissions from ContextView flows into runtime token minting
- [x] Unsigned mode works without changes (all permissions granted)
- [x] **📝 All fulldocs updated for changed services** (Dismissed)
- [x] **📝 Starlight docs site updated** (Dismissed)
