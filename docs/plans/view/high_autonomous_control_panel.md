# ContextView: Autonomous Control Panel (Read-Write Dashboard)

> **Status**: 📋 Planning
> **Created**: 2026-02-18
> **Priority**: 🔴 HIGH
> **Scope**: View (Dashboard, AdminService, MCP), Router (HITL bridge), Brain (tenant enforcement), Shield (token minting)
> **Blast Radius**: High (View + Router + Brain + Shield)
> **Depends on**: `token-enforcement-plan.md`, `router/high_runtime_dispatcher_and_sandboxes.md` (Phase 3: HITL), `shield/high_secrets_vault_and_encryption.md`

---

## 0. Executive Summary

Transform ContextView from a **Read-Only observability dashboard** into an **Autonomous Read-Write Control Panel** — the operational heart of the AI Operating System. A dashboard that can only read becomes boring. A dashboard that can **command** becomes the **nerve center**.

### Current State (Read-Only)

| Capability | Status | Mechanism |
|------------|--------|-----------|
| Trace browsing | ✅ Done | Direct SQL to `brain.agent_traces` via `brain_db.py` |
| Agent config CRUD | ✅ Done | Django ORM (`Agent` model) |
| Memory browsing | ✅ Done | Direct SQL to `brain.episodic_events` |
| Knowledge browsing | ✅ Done | Direct SQL to `brain.knowledge_nodes` |
| Analytics & charts | ✅ Done | `get_analytics_summary()` in `brain_db.py` |
| Langfuse cross-referencing | ✅ Done | `get_langfuse_url()` URL builder |
| AdminService gRPC (11 RPCs) | ✅ Done | Read-heavy RPCs |
| MCP Server (7 tools) | ✅ Done | All `query` tagged |

### Target State (Read-Write)

| Capability | Status | Mechanism |
|------------|--------|-----------|
| **HITL Inbox** | 📋 Planned | WebSocket push from Router → View UI with Approve/Deny buttons |
| **Retry Trace** | 📋 Planned | View → Router gRPC: resume graph from failure checkpoint |
| **Trigger Worker Jobs** | 📋 Planned | View → Worker (Temporal): start workflows on demand |
| **Multi-Tenant Security** | 📋 Planned | ContextToken `allowed_tenants` enforcement at Brain SQL level |
| **Agent Control** | 📋 Planned | Pause/Resume agents, rotate API keys, update tool policies |

---

## 1. Architecture: Read-Write Data Flow

```
┌──────────────────────────────────────────────────────────────────────────┐
│                         ContextView (Django)                              │
│                                                                          │
│  ┌─────────────────────────────────────────────────────────────────────┐ │
│  │                        Browser (Dashboard UI)                       │ │
│  │                                                                     │ │
│  │  ┌────────────┐  ┌────────────┐  ┌────────────┐  ┌─────────────┐  │ │
│  │  │ HITL Inbox │  │ Retry Trace│  │ Jobs Panel │  │ Tenant Picker│  │ │
│  │  │ ⬡ Approve  │  │ ↻ Rerun    │  │ ▶ Run Now! │  │ 🏥 Clinic A │  │ │
│  │  │ ✕ Deny     │  │ from step  │  │ Harvester  │  │ 🏗️ Tenant B │  │ │
│  │  └─────┬──────┘  └─────┬──────┘  └──────┬─────┘  └──────┬──────┘  │ │
│  │        │               │                │               │          │ │
│  └────────┼───────────────┼────────────────┼───────────────┼──────────┘ │
│           │               │                │               │            │
│  ┌────────▼───────────────▼────────────────▼───────────────▼──────────┐ │
│  │              Django Views / API Endpoints                          │ │
│  │  POST /dashboard/hitl/approve/     POST /dashboard/jobs/trigger/   │ │
│  │  POST /dashboard/traces/{id}/retry/ GET  /dashboard/hitl/inbox/    │ │
│  └────────┬───────────────┬────────────────┬───────────────┬──────────┘ │
│           │               │                │               │            │
└───────────┼───────────────┼────────────────┼───────────────┼────────────┘
            │               │                │               │
    ┌───────▼───────┐ ┌─────▼──────┐ ┌──────▼──────┐ ┌─────▼──────────┐
    │   Router      │ │   Router   │ │   Worker    │ │   Brain        │
    │   gRPC        │ │   gRPC     │ │   Temporal  │ │   gRPC / SQL   │
    │               │ │            │ │             │ │                │
    │ ApproveHITL() │ │ RetryTrace │ │ StartWF()  │ │ All reads are  │
    │ DenyHITL()    │ │ from Redis │ │ HarvesterWF│ │ filtered by    │
    │               │ │ checkpoint │ │ MatcherWF  │ │ ContextToken   │
    │ ToolRisk      │ │            │ │            │ │ allowed_tenants│
    └───────────────┘ └────────────┘ └────────────┘ └────────────────┘
```

---

## 2. HITL Inbox (Human-in-the-Loop Approval)

**The single most powerful feature.** When a Router agent encounters a `ToolRisk.CONFIRM` tool (e.g., `execute_sql_write`, `deploy_infrastructure`, `delete_data`), the graph **pauses** and the pending action appears in ContextView's HITL Inbox.

### 2.1 HITL Flow

```
Agent (Router)                    Redis                    ContextView
     │                              │                           │
     │  Tool: delete_data           │                           │
     │  Risk: CONFIRM               │                           │
     │──── Pause graph ────────────▶│                           │
     │     Store state +            │                           │
     │     approval_request to      │                           │
     │     key: hitl:{approval_id}  │                           │
     │                              │                           │
     │                              │◀──── Poll / Subscribe ────│
     │                              │      (WebSocket or        │
     │                              │       Redis PubSub)       │
     │                              │                           │
     │                              │      UI shows:            │
     │                              │      🟡 Waiting: delete_data
     │                              │      Args: {table: "users"}
     │                              │      Agent: dispatcher    │
     │                              │      [Approve] [Deny]     │
     │                              │                           │
     │                              │◀──── POST /hitl/approve/ ─│
     │                              │      approval_id=abc123   │
     │                              │                           │
     │◀── Resume graph ────────────│                           │
     │    (Redis pub/sub signal)    │                           │
     │                              │                           │
     │  Execute: delete_data        │                           │
     │  Trace status: ✅ Completed  │                           │
```

### 2.2 Redis Key Schema

```
# Pending approval request (TTL: configurable, default 5 min)
hitl:{approval_id} = {
    "approval_id": "abc-123",
    "trace_id": "trace-456",
    "agent_id": "dispatcher",
    "tenant_id": "med_clinic_1",
    "tool_name": "execute_sql_write",
    "tool_args": {"query": "DROP TABLE temp_data", "database": "client_db"},
    "risk_level": "confirm",
    "graph_name": "sql_analytics",
    "graph_checkpoint": "... LangGraph serialized state ...",
    "requested_at": "2026-02-18T06:00:00Z",
    "timeout_at": "2026-02-18T06:05:00Z",
    "status": "pending"  # pending → approved → denied → expired
}

# Active approvals index (sorted set by requested_at)
hitl:inbox:pending = [approval_id_1, approval_id_2, ...]

# Approval response channel (pub/sub)
hitl:response:{approval_id} → {"action": "approve" | "deny", "by": "admin@cu", "at": "..."}
```

### 2.3 View: HITL Endpoints

```python
# dashboard/views/hitl.py

def hitl_inbox(request):
    """Render HITL inbox with pending approval requests."""
    # Read from Redis sorted set
    pending = redis.zrangebyscore("hitl:inbox:pending", "-inf", "+inf")
    approvals = [json.loads(redis.get(f"hitl:{aid}")) for aid in pending]
    return render(request, "dashboard/hitl_inbox.html", {"approvals": approvals})


@require_POST
@login_required
def hitl_approve(request, approval_id):
    """Approve a pending HITL request."""
    # 1. Verify user has admin permissions (ContextToken check)
    # 2. Update Redis key status to "approved"
    # 3. Publish response to hitl:response:{approval_id}
    # 4. Router picks up and resumes graph
    redis.hset(f"hitl:{approval_id}", "status", "approved")
    redis.publish(f"hitl:response:{approval_id}", json.dumps({
        "action": "approve",
        "by": request.user.email,
        "at": datetime.utcnow().isoformat(),
    }))
    return JsonResponse({"status": "approved"})


@require_POST
@login_required
def hitl_deny(request, approval_id):
    """Deny a pending HITL request."""
    reason = request.POST.get("reason", "Denied by admin")
    redis.hset(f"hitl:{approval_id}", mapping={"status": "denied", "deny_reason": reason})
    redis.publish(f"hitl:response:{approval_id}", json.dumps({
        "action": "deny",
        "by": request.user.email,
        "reason": reason,
        "at": datetime.utcnow().isoformat(),
    }))
    return JsonResponse({"status": "denied"})
```

### 2.4 UI: HITL Inbox Template

The HITL Inbox should be a prominent tab in the dashboard navigation with a **live badge counter**:

```
┌─────────────────────────────────────────────────────────────────────────┐
│  Dashboard │ Traces │ Agents │ Memory │ Events │ 🔔 HITL Inbox (3)  │ Jobs │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ⚠️ Pending Approvals                                                   │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │ 🟡 execute_sql_write — DROP TABLE temp_data                       │ │
│  │    Agent: dispatcher  │  Tenant: med_clinic_1  │  2 min ago       │ │
│  │    Graph: sql_analytics  │  Risk: 🔴 CONFIRM                     │ │
│  │    ┌──────────────┐  ┌──────────────┐                             │ │
│  │    │ ✅ Approve    │  │ ❌ Deny       │                             │ │
│  │    └──────────────┘  └──────────────┘                             │ │
│  └────────────────────────────────────────────────────────────────────┘ │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │ 🟡 deploy_infrastructure — pulumi up (contextmed-prod)                  │ │
│  │    Agent: devops  │  Tenant: contextmed  │  5 min ago                   │ │
│  │    ┌──────────────┐  ┌──────────────┐                             │ │
│  │    │ ✅ Approve    │  │ ❌ Deny       │                             │ │
│  │    └──────────────┘  └──────────────┘                             │ │
│  └────────────────────────────────────────────────────────────────────┘ │
│                                                                         │
│  📋 Recent Decisions                                                    │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │ ✅ Approved: send_email — 10 min ago — by admin@contextunity.com  │ │
│  │ ❌ Denied:  delete_data — 1 hour ago — "Not authorized for prod"  │ │
│  └────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────┘
```

### 2.5 Cross-Reference: Router HITL Integration

This plan **extends** `router/high_runtime_dispatcher_and_sandboxes.md` Phase 3 (ToolRisk HITL). The Router's `HITLManager` sends approval requests to:

1. **Telegram** (push notification — already planned)
2. **ContextView WebSocket** (real-time inbox — **this plan**)
3. **Redis PubSub** (fallback for CLI listeners)

ContextView becomes the **primary admin UI** for HITL approvals, replacing ad-hoc Telegram buttons.

---

## 3. Retry Trace (Rerun from Failure)

When a trace fails at a specific step (e.g., `execute_sql` times out due to client DB), the admin should be able to click **[↻ Rerun from failure]** in the trace detail view.

### 3.1 How It Works

```
View (Trace Detail)                   Router (gRPC)                    Redis
       │                                    │                            │
       │  Click [↻ Rerun from failure]      │                            │
       │                                    │                            │
       │  POST /traces/{trace_id}/retry/    │                            │
       │  ───────────────────────────────▶  │                            │
       │     payload: {                     │                            │
       │       trace_id: "abc-123",         │                            │
       │       from_step: "execute_sql",    │◀── Load checkpoint ────────│
       │       override_params: {}          │    from Redis/LangGraph    │
       │     }                              │                            │
       │                                    │                            │
       │                                    │── Resume graph ──────────▶│
       │                                    │   from checkpoint          │
       │                                    │                            │
       │◀── New trace_id returned ──────── │                            │
       │    "retry-def-456"                 │                            │
       │    Redirect to new trace           │                            │
```

### 3.2 Requirements

1. **Router must checkpoint graph state to Redis** (already planned in `router/high_runtime_dispatcher_and_sandboxes.md` Phase 4: Persistent Session)
2. **New AdminService RPC: `RetryTrace`**
3. **Brain must store the `parent_trace_id` field** — so retried traces link back to the original
4. **UI: Retry button** visible only on traces with status `error` or `timeout`

### 3.3 New AdminService RPC

```protobuf
// protos/admin.proto (addition)
// RetryTrace is exposed by AdminService and proxied to Router
rpc RetryTrace (ContextUnit) returns (ContextUnit);
// Request payload: { trace_id, from_step, override_params }
// Response payload: { new_trace_id, status }
```

### 3.4 View Implementation

```python
# dashboard/views/traces.py (addition)

@require_POST
@login_required
def retry_trace(request, trace_id):
    """Retry a failed trace from its failure point."""
    # 1. Load trace from Brain to verify it exists and failed
    trace = brain_db.get_trace_by_id(trace_id)
    if not trace:
        return JsonResponse({"error": "Trace not found"}, status=404)

    # 2. Send retry request to Router via AdminService gRPC
    admin_client = get_admin_client()
    response = await admin_client.retry_trace(
        trace_id=trace_id,
        from_step=request.POST.get("from_step", ""),
    )

    # 3. Redirect to new trace
    new_trace_id = response.payload.get("new_trace_id")
    return redirect("dashboard:trace_detail", trace_id=new_trace_id)
```

---

## 4. Trigger Worker Jobs

A dedicated **Jobs** tab where the admin can manually trigger Worker workflows on demand.

### 4.1 Job Registry

```python
# contextunity/data/job_registry.py

JOB_REGISTRY = {
    "harvester_run": {
        "label": "🕷️ Run Harvester Now",
        "description": "Start a harvester crawl for a specific supplier",
        "workflow": "HarvesterCrawlWorkflow",
        "queue": "harvester-queue",
        "params": [
            {"name": "supplier_id", "type": "select", "required": True},
            {"name": "limit", "type": "number", "default": 100},
        ],
        "risk": "moderate",  # No HITL needed
    },
    "matcher_run": {
        "label": "🔗 Run Product Matcher",
        "description": "Match unlinked products via RLM decomposition",
        "workflow": "BulkMatchProductsWorkflow",
        "queue": "matcher-queue",
        "params": [
            {"name": "tenant_id", "type": "text", "required": True},
            {"name": "batch_size", "type": "number", "default": 50},
        ],
        "risk": "moderate",
    },
    "news_discovery": {
        "label": "📰 Run News Discovery",
        "description": "Discover and process new articles",
        "workflow": "NewsDiscoveryWorkflow",
        "queue": "news-queue",
        "params": [
            {"name": "feed_urls", "type": "textarea", "required": True},
        ],
        "risk": "safe",
    },
    "agent_sync": {
        "label": "🔄 Sync Agents from Brain",
        "description": "Discover and sync agent configs from Brain traces",
        "workflow": None,  # Direct function call
        "handler": "brain_db.sync_agents_from_traces",
        "params": [],
        "risk": "safe",
    },
}
```

### 4.2 UI: Jobs Panel

```
┌─────────────────────────────────────────────────────────────────────────┐
│  Dashboard │ Traces │ Agents │ Memory │ Events │ HITL Inbox │ 🚀 Jobs │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  Available Jobs                                                         │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │ 🕷️ Run Harvester Now                                              │ │
│  │    Start a harvester crawl for a specific supplier                │ │
│  │    Supplier: [▼ Select supplier]  Limit: [100]                    │ │
│  │    ┌──────────────┐                                               │ │
│  │    │ ▶ Run Now     │                                               │ │
│  │    └──────────────┘                                               │ │
│  └────────────────────────────────────────────────────────────────────┘ │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │ 🔗 Run Product Matcher                                            │ │
│  │    Match unlinked products via RLM decomposition                  │ │
│  │    Tenant: [________]  Batch: [50]                                │ │
│  │    ┌──────────────┐                                               │ │
│  │    │ ▶ Run Now     │                                               │ │
│  │    └──────────────┘                                               │ │
│  └────────────────────────────────────────────────────────────────────┘ │
│                                                                         │
│  📋 Running Jobs                                                        │
│  ┌────────────────────────────────────────────────────────────────────┐ │
│  │ 🕷️ Harvester — supplier: abris — Started 3 min ago — ⏳ Running  │ │
│  │ 📰 News Discovery — Started 12 min ago — ✅ Completed             │ │
│  └────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────┘
```

### 4.3 View Endpoint

```python
# dashboard/views/jobs.py

@require_POST
@login_required
def trigger_job(request, job_key):
    """Trigger a Worker job on demand."""
    job = JOB_REGISTRY.get(job_key)
    if not job:
        return JsonResponse({"error": "Unknown job"}, status=404)

    # Collect params from POST
    params = {}
    for p in job["params"]:
        val = request.POST.get(p["name"], p.get("default"))
        if p.get("required") and not val:
            return JsonResponse({"error": f"Missing: {p['name']}"}, status=400)
        params[p["name"]] = val

    if job.get("handler"):
        # Direct function call (e.g., sync_agents)
        from contextunity.data import brain_db
        result = getattr(brain_db, job["handler"].split(".")[-1])()
        return JsonResponse({"status": "completed", "result": result})

    # Temporal workflow trigger
    from contextunity.core import WorkerClient
    worker = WorkerClient()
    workflow_id = await worker.start_workflow(
        workflow_name=job["workflow"],
        queue=job["queue"],
        args=params,
    )
    return JsonResponse({"status": "started", "workflow_id": workflow_id})
```

---

## 5. Multi-Tenant Security (The "God Admin" Problem)

### 5.1 The Problem

ContextView is the **admin panel for ALL tenants**. If an attacker or careless developer gains access to the frontend, they must NOT see all tenants' data simultaneously.

### 5.2 The Solution: ContextToken Tenant Enforcement

Security is enforced at the **data plane** (Brain's SQL layer), NOT in frontend `if/else` checks.

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        Token-Based Tenant Isolation                      │
│                                                                          │
│  ┌─────────────────┐     ┌───────────────────┐     ┌────────────────┐  │
│  │   Super Admin    │     │   Tenant Admin     │     │   API Client   │  │
│  │   (Your login)   │     │   (Client login)   │     │   (SaaS SDK)   │  │
│  │                  │     │                    │     │                │  │
│  │ ContextToken:    │     │ ContextToken:      │     │ ContextToken:  │  │
│  │ allowed_tenants  │     │ allowed_tenants    │     │ allowed_tenants│  │
│  │ = []  (= ALL)    │     │ = ["med_clinic_1"] │     │ = ["contextmed"]     │  │
│  │                  │     │                    │     │                │  │
│  │ UI: Tenant       │     │ UI: Sees ONLY      │     │ API: Returns   │  │
│  │ dropdown with    │     │ med_clinic_1 data   │     │ only contextmed data │  │
│  │ ALL tenants      │     │ (no dropdown)       │     │                │  │
│  └────────┬─────────┘     └────────┬───────────┘     └───────┬────────┘  │
│           │                        │                          │           │
│  ┌────────▼────────────────────────▼──────────────────────────▼────────┐ │
│  │                         ContextBrain                                │ │
│  │                                                                     │ │
│  │  BrainPermissionInterceptor:                                        │ │
│  │  1. Extract ContextToken from gRPC metadata                         │ │
│  │  2. Check token.can_access_tenant(tenant_id)                        │ │
│  │  3. If allowed_tenants == [] → admin mode (all tenants)             │ │
│  │  4. If allowed_tenants == ["X"] → SQL WHERE tenant_id IN ('X')      │ │
│  │                                                                     │ │
│  │  Result: EVEN IF frontend sends "give me all traces",               │ │
│  │  Brain physically returns ONLY the allowed tenant's data.           │ │
│  └─────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────┘
```

### 5.3 ContextToken Already Supports This

From `cu/core/tokens.py` (current implementation):

```python
@dataclass
class ContextToken:
    token_id: str
    permissions: tuple[str, ...]
    allowed_tenants: tuple[str, ...]  # ← THE KEY FIELD
    # ...

    def can_access_tenant(self, tenant_id: str) -> bool:
        """Returns True if:
        - allowed_tenants is empty (admin token — unrestricted), OR
        - tenant_id is in allowed_tenants
        """
        if not tenant_id:
            return False  # abuse prevention
        if not self.allowed_tenants:
            return True   # admin: empty = all
        return tenant_id in self.allowed_tenants
```

### 5.4 Brain Already Enforces This

From `cu/brain/service/interceptors.py` and `helpers.py`:

```python
# interceptors.py
def check_permission(token, required, *, tenant_id=None):
    if tenant_id and hasattr(token, "can_access_tenant"):
        if not token.can_access_tenant(tenant_id):
            return f"tenant access denied: {tenant_id}"

# helpers.py — validate_tenant_access()
def validate_tenant_access(token, tenant_id, context):
    if hasattr(token, "can_access_tenant") and not token.can_access_tenant(tenant_id):
        context.abort(grpc.StatusCode.PERMISSION_DENIED, ...)
```

**Every Brain handler** already calls `validate_tenant_access(token, params.tenant_id, context)`. The enforcement exists — View just needs to **send the correct ContextToken** with every request.

### 5.5 View: Token-Scoped SQL Queries

Currently `brain_db.py` reads directly from Brain's PostgreSQL schema via raw SQL. **This is the security gap**: direct SQL bypasses Brain's interceptor.

**Solution**: Add mandatory `tenant_id` filtering to all `brain_db.py` queries based on the session's ContextToken:

```python
# brain_db.py — enhanced with tenant scoping

def get_traces(
    limit=100,
    tenant_id=None,
    token: ContextToken | None = None,  # ← NEW
    **kwargs,
):
    """Read traces with tenant enforcement from ContextToken."""
    effective_tenant = _resolve_tenant(tenant_id, token)
    # ... existing query with WHERE tenant_id = effective_tenant ...


def _resolve_tenant(
    explicit_tenant: str | None,
    token: ContextToken | None,
) -> str | None:
    """Resolve effective tenant_id from token and explicit value.

    Rules:
    - If token has allowed_tenants, force filter to those tenants
    - If token is admin (empty allowed_tenants), use explicit_tenant or None
    - If no token, allow None (dev mode / local only)
    """
    if token and token.allowed_tenants:
        # Non-admin: force the first tenant (multi-tenant tokens pick from UI)
        if explicit_tenant and explicit_tenant in token.allowed_tenants:
            return explicit_tenant
        return token.allowed_tenants[0]
    return explicit_tenant
```

### 5.6 View: User Roles

| Role | ContextToken | UI Capabilities |
|------|-------------|-----------------|
| **SuperAdmin** (You) | `allowed_tenants=[]`, `permissions=["admin:*"]` | Tenant picker dropdown, all features, HITL approve, job triggers |
| **TenantAdmin** (Client) | `allowed_tenants=["med_clinic_1"]`, `permissions=["view:read", "hitl:approve"]` | Single-tenant view, approve HITL for own tenant only |
| **TenantViewer** (Client staff) | `allowed_tenants=["med_clinic_1"]`, `permissions=["view:read"]` | Read-only dashboard for own tenant |
| **Service Account** | `allowed_tenants=["contextmed"]`, `permissions=["admin:traces:read"]` | API-only access for monitoring integrations |

### 5.7 View: Django Authentication → ContextToken Bridge

```python
# contextunity/middleware/token_middleware.py

class ContextTokenMiddleware:
    """Attach ContextToken to Django request from session/OAuth."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            # Mint or load token from session
            token = self._get_or_mint_token(request.user)
            request.context_token = token
        else:
            request.context_token = None
        return self.get_response(request)

    def _get_or_mint_token(self, user) -> ContextToken:
        """Mint ContextToken from Django user profile.

        User.profile stores: allowed_tenants, permissions
        SuperAdmin (is_superuser=True) gets empty allowed_tenants.
        """
        from contextunity.core import TokenBuilder

        builder = TokenBuilder()
        if user.is_superuser:
            return builder.mint_root(
                user_ctx=user.username,
                permissions=("admin:*",),
                ttl_s=3600 * 8,  # 8 hours
                allowed_tenants=(),  # empty = god mode
                user_id=str(user.pk),
            )

        # Tenant user — load from profile
        profile = getattr(user, "tenant_profile", None)
        tenants = tuple(profile.allowed_tenants) if profile else ()
        perms = tuple(profile.permissions) if profile else ("view:read",)

        return builder.mint_root(
            user_ctx=user.username,
            permissions=perms,
            ttl_s=3600 * 8,
            allowed_tenants=tenants,
            user_id=str(user.pk),
        )
```

---

## 6. New Models

### 6.1 TenantProfile (Django)

```python
# contextunity/models.py (addition)

class TenantProfile(models.Model):
    """Maps Django users to ContextToken tenant scopes.

    SuperAdmins (is_superuser=True) don't need a profile — they get
    empty allowed_tenants automatically. This model is for tenant
    users (clients) only.
    """
    user = models.OneToOneField(
        "auth.User", on_delete=models.CASCADE, related_name="tenant_profile"
    )
    allowed_tenants = models.JSONField(default=list)  # ["med_clinic_1"]
    permissions = models.JSONField(default=list)      # ["view:read", "hitl:approve"]

    class Meta:
        db_table = "tenant_profiles"
        verbose_name = "Tenant Profile"
```

### 6.2 HITLDecision (Django — for audit trail)

```python
# contextunity/models.py (addition)

class HITLDecision(models.Model):
    """Audit trail for HITL approval decisions."""

    class Action(models.TextChoices):
        APPROVED = "approved"
        DENIED = "denied"
        EXPIRED = "expired"

    approval_id = models.CharField(max_length=255, unique=True)
    trace_id = models.CharField(max_length=255)
    agent_id = models.CharField(max_length=255)
    tenant_id = models.CharField(max_length=255)
    tool_name = models.CharField(max_length=255)
    tool_args = models.JSONField(default=dict)
    action = models.CharField(max_length=20, choices=Action.choices)
    decided_by = models.ForeignKey("auth.User", null=True, on_delete=models.SET_NULL)
    reason = models.TextField(blank=True)
    decided_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "hitl_decisions"
        verbose_name = "HITL Decision"
        ordering = ["-decided_at"]
```

---

## 7. New AdminService RPCs

Extend the existing 11 RPCs with Write operations:

| RPC | Category | Direction | Description |
|-----|----------|-----------|-------------|
| `ApproveHITL` | HITL | Write | Approve pending HITL request. Publishes to Redis. |
| `DenyHITL` | HITL | Write | Deny pending HITL request with reason. |
| `ListPendingHITL` | HITL | Read | List pending HITL approval requests. |
| `RetryTrace` | Traces | Write | Rerun graph from failure checkpoint. Proxied to Router. |
| `TriggerJob` | Jobs | Write | Start a Worker workflow on demand. |
| `GetJobStatus` | Jobs | Read | Check status of a triggered job (Temporal query). |
| `PauseAgent` | Agents | Write | Set agent status to "paused" (skip dispatching). |
| `ResumeAgent` | Agents | Write | Set agent status to "active". |

New total: **19 RPCs** (11 existing + 8 new)

---

## 8. New MCP Tools

Extend the existing 7 tools with Write operations:

| Tool | Tags | Description |
|------|------|-------------|
| `approve_hitl` | hitl, write | Approve a pending HITL request by approval_id |
| `deny_hitl` | hitl, write | Deny a pending HITL request |
| `list_pending_hitl` | hitl, query | List pending HITL approvals |
| `trigger_job` | jobs, write | Trigger a Worker job |
| `retry_trace` | traces, write | Retry a failed trace |

New total: **12 MCP tools** (7 existing + 5 new)

---

## 9. Use Cases

### 9.1 CONTEXTMED Healthcare — Chief Medical Officer Dashboard

**Scenario**: Hospital chief logs into `med.contextrouter.org/dashboard/`.

- Token: `allowed_tenants=["contextmed_clinic_A"]`, `permissions=["view:read", "hitl:approve"]`
- UI: Sees **only** traces from CONTEXTMED Clinic A
- HITL: Can approve SQL queries that the AI agent wants to run on their database
- Jobs: Cannot trigger global jobs (only tenant-scoped ones)
- **Brain protection**: Even if the chief tries to manipulate API requests, Brain returns only `contextmed_clinic_A` data

### 9.2 SuperAdmin — Complete Control

**Scenario**: You (the owner) log into the same URL.

- Token: `allowed_tenants=[]`, `permissions=["admin:*"]`
- UI: Tenant picker dropdown — switch between all tenants
- HITL: Approve/deny any pending request across all tenants
- Jobs: Trigger any workflow (Harvester, Matcher, News)
- Retry: Rerun any failed trace from any checkpoint

### 9.3 DevOps Bot — Automated Monitoring

**Scenario**: A MCP-connected monitoring agent queries View.

- Token: `allowed_tenants=[]`, `permissions=["admin:traces:read", "admin:health:read"]`
- Can read all traces and health data but CANNOT approve HITL or trigger jobs

---

## 10. Implementation Roadmap

### Phase 1: Tenant Scoping (3 days) — Foundation

- [ ] 1.1 Create `TenantProfile` Django model + migration
- [ ] 1.2 Create `ContextTokenMiddleware` — mint ContextToken from Django session
- [ ] 1.3 Add `_resolve_tenant()` to `brain_db.py` — scope all SQL queries
- [ ] 1.4 Add **tenant picker dropdown** to dashboard header (SuperAdmin only)
- [ ] 1.5 Wire `request.context_token` into all dashboard views
- [ ] 1.6 Tests: tenant isolation (user A can't see user B data)
- [ ] 1.7 **Graph topology dashboard**: display compiled graph topology from stored manifest metadata. Expose via Admin gRPC. *(Moved from [Graph Compiler 5.13](../router/high_graph_compiler.md))*
- Files: `models.py`, `middleware/token_middleware.py`, `data/brain_db.py`, `views/*.py`
- Risk: **High** — must not break existing admin access
- Depends on: `token-enforcement-plan.md` Phase 1

### Phase 2: HITL Inbox (5 days) — The Crown Jewel

- [ ] 2.1 Create `dashboard/views/hitl.py` — inbox, approve, deny views
- [ ] 2.2 Create `templates/dashboard/hitl_inbox.html`
- [ ] 2.3 Add Redis integration for HITL key reads (poll or WebSocket)
- [ ] 2.4 Create `HITLDecision` model + migration (audit trail)
- [ ] 2.5 Add `ApproveHITL`, `DenyHITL`, `ListPendingHITL` RPCs to AdminService
- [ ] 2.6 Add live badge counter in navbar (JS polling or WebSocket)
- [ ] 2.7 Add MCP tools: `approve_hitl`, `deny_hitl`, `list_pending_hitl`
- [ ] 2.8 Tests: approve flow, deny flow, expiration, audit logging
- Files: `views/hitl.py`, `templates/dashboard/hitl_inbox.html`, `models.py`, `service/admin_service.py`, `mcp/server.py`
- Risk: **Critical** — must coordinate with Router HITL implementation
- Depends on: Phase 1, `router/high_runtime_dispatcher_and_sandboxes.md` Phase 3

### Phase 3: Jobs Panel (3 days)

- [ ] 3.1 Create `data/job_registry.py` — configurable job definitions
- [ ] 3.2 Create `dashboard/views/jobs.py` — trigger, status views
- [ ] 3.3 Create `templates/dashboard/jobs.html`
- [ ] 3.4 Add `TriggerJob`, `GetJobStatus` RPCs to AdminService
- [ ] 3.5 Add MCP tool: `trigger_job`
- [ ] 3.6 Add WorkerClient integration (Temporal workflow start)
- [ ] 3.7 Tests: trigger job, verify Temporal workflow started
- Files: `data/job_registry.py`, `views/jobs.py`, `templates/dashboard/jobs.html`, `service/admin_service.py`
- Risk: **Medium** — requires WorkerClient SDK support
- Depends on: Phase 1

### Phase 4: Retry Trace (3 days)

- [ ] 4.1 Add `RetryTrace` RPC to AdminService (proxy to Router)
- [ ] 4.2 Add retry button in `trace_detail.html` (only for failed traces)
- [ ] 4.3 Add `parent_trace_id` field to Brain's `agent_traces` schema
- [ ] 4.4 Update Router to expose `RetryTrace` via gRPC
- [ ] 4.5 Add MCP tool: `retry_trace`
- [ ] 4.6 Tests: retry flow, trace lineage (parent → child)
- Files: `service/admin_service.py`, `templates/dashboard/trace_detail.html`
- Risk: **High** — depends on Router graph checkpoint implementation
- Depends on: `router/high_runtime_dispatcher_and_sandboxes.md` Phase 4

### Phase 5: Agent Control (2 days)

- [ ] 5.1 Add `PauseAgent`, `ResumeAgent` RPCs to AdminService
- [ ] 5.2 Add pause/resume buttons in `agent_detail.html`
- [ ] 5.3 Wire status changes to Router (Router skips paused agents)
- [ ] 5.4 Tests: pause agent → verify Router skips it
- Files: `service/admin_service.py`, `templates/dashboard/agent_detail.html`
- Risk: **Medium** — requires Router to respect agent status
- Depends on: Phase 1

### Phase 6: WebSocket Real-Time Updates (3 days)

- [ ] 6.1 Add Django Channels or SSE endpoint for live HITL updates
- [ ] 6.2 Live badge counter for HITL inbox
- [ ] 6.3 Live job status updates (running → completed)
- [ ] 6.4 Live trace updates (new traces appear in list)
- Files: `routing.py`, consumer or SSE endpoint
- Risk: **Medium** — Django Channels adds a dependency
- Depends on: Phase 2, Phase 3

---

## 11. Risks & Mitigations

| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| Tenant isolation bypass via direct SQL | High | Critical | `_resolve_tenant()` enforcement in brain_db.py + integration tests |
| HITL approval timeout without notification | Medium | High | Multiple channels (View + Telegram), configurable timeout |
| Retry creates infinite loops | Low | Medium | Max retry count per trace (3), exponential backoff |
| Job trigger abuse (run Harvester 1000x) | Medium | Medium | Rate limiting on trigger endpoint, role-based access |
| Brain data visible without token (dev mode) | High | High | Token middleware mandatory in production, warn in dev |
| WebSocket/SSE adds Django Channels dependency | Medium | Low | Start with polling (Phase 2), upgrade to WebSocket (Phase 6) |

---

## 12. Success Criteria

- [ ] SuperAdmin sees all tenants via dropdown, TenantAdmin sees only their data
- [ ] HITL Inbox shows pending approvals with Approve/Deny buttons
- [ ] Approved HITL request resumes Router graph execution
- [ ] Denied HITL request stops tool execution with audit trail
- [ ] Jobs panel triggers Worker workflows and shows live status
- [ ] Failed trace can be retried from failure point
- [ ] Paused agent is skipped by Router dispatcher
- [ ] All 19 AdminService RPCs operational
- [ ] All 12 MCP tools operational
- [ ] Zero data leakage between tenants (integration test verified)

---

## 13. File Impact Summary

| File | Action | Lines δ |
|------|--------|---------|
| `models.py` | Add `TenantProfile`, `HITLDecision` | +40 |
| `middleware/token_middleware.py` | New | +60 |
| `data/brain_db.py` | Add `_resolve_tenant()`, scope queries | +30 |
| `data/job_registry.py` | New | +50 |
| `views/hitl.py` | New | +100 |
| `views/jobs.py` | New | +80 |
| `views/traces.py` | Add retry endpoint | +30 |
| `templates/dashboard/hitl_inbox.html` | New | +120 |
| `templates/dashboard/jobs.html` | New | +100 |
| `service/admin_service.py` | Add 8 RPCs | +200 |
| `mcp/server.py` | Add 5 tools | +80 |
| `urls.py` | Add HITL, Jobs, Retry routes | +15 |
| **Total** | | **~905** |

---

*Cross-references:*
- `router/high_runtime_dispatcher_and_sandboxes.md` — Phase 3 (ToolRisk HITL), Phase 4 (Persistent Session)
- `token-enforcement-plan.md` — Phase 1 (Unified interceptor), Phase 2 (Client tokens)
- `shield/high_secrets_vault_and_encryption.md` — Token minting via Shield
- `unity/high_federated_tool_execution.md` — BiDi Binding, project-local tool execution

*Last updated: 2026-02-18*
