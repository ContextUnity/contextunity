# Permission System

ContextUnity uses a hierarchical permission system based on `domain:action` strings.

---

## Permission Format

```
{domain}:{action}
```

- **domain** — service or resource namespace (e.g. `brain`, `memory`, `tool`)
- **action** — specific operation (e.g. `read`, `write`, `execute`)

---

## Permission Tree

### Service Access

| Permission | Grants | Used By |
|---|---|---|
| `brain:read` | Read from Brain (Search, GraphSearch, GetTaxonomy) | Router, Commerce, View |
| `brain:write` | Write to Brain (IngestDocument, DeleteDocument) | Router, Commerce, Worker |
| `memory:read` | Read memory (GetRecentEpisodes, GetUserFacts) | Router, Worker |
| `memory:write` | Write memory (AddEpisode, UpsertFact) | Router, Worker |
| `trace:read` | Read traces (GetTraces) | View |
| `trace:write` | Write traces (LogTrace) | Router, Worker, Zero |
| `zero:anonymize` | Anonymize PII | Router |
| `zero:deanonymize` | Deanonymize PII | Router |
| `zero:check_pii` | Check for PII in text | Router |
| `zero:*` | Wildcard — all Zero operations | Router |
| `router:invoke` | Invoke Router agent (ExecuteAgent, StreamAgent) | NSZU, CLI clients |
| `dispatcher:execute` | Execute dispatcher (ExecuteDispatcher, StreamDispatcher) | NSZU, CLI clients |
| `worker:execute` | Execute workflows (StartWorkflow, ExecuteCode) | Router |
| `worker:read` | Read task status (GetTaskStatus) | Router, View |
| `shield:check` | Check security policies | Router |
| `tools:register` | Register tools (generic) | NSZU |

### Graph Access

| Permission | Grants |
|---|---|
| `graph:rag` | RAG retrieval graph |
| `graph:commerce` | Commerce search graph |
| `graph:news` | News engine graph |
| `graph:medical` | Medical AI graph |
| `graph:dispatcher` | Dispatcher agent graph |
| `graph:*` | Wildcard — all graphs |

### Tool Access

| Permission | Grants |
|---|---|
| `tool:brain_search` | Brain search tool |
| `tool:web_search` | Web search tool |
| `tool:memory` | Memory tools |
| `tool:sql` | SQL execution |
| `tool:file` | File operations |
| `tool:api` | API calls |
| `tool:*` | Wildcard — all tools |

### Admin Access

| Permission | Grants |
|---|---|
| `admin:read` | Read admin dashboard |
| `admin:write` | Write admin operations |
| `admin:trace` | Access all traces |
| `admin:all` | Full admin access (expands to all permissions) |

---

## Wildcards

Permissions support wildcard expansion via `expand_permissions()`:

```python
# zero:* expands to:
# zero:anonymize, zero:deanonymize, zero:check_pii, zero:audit

# admin:all expands to ALL known permissions

# tool:* expands to all tool permissions
```

### Expansion Logic

```python
from contextcore.permissions import expand_permissions

expanded = expand_permissions(["zero:*"])
# → {"zero:anonymize", "zero:deanonymize", "zero:check_pii", "zero:audit"}
```

---

## Service Token Assignments

Each service creates a singleton token with exactly the permissions it needs:

| Service → Target | Token ID | Permissions |
|---|---|---|
| **Router → Brain** | `router-brain-service` | `brain:read`, `brain:write`, `memory:read`, `memory:write`, `trace:write` |
| **Commerce → Brain** | `commerce-brain-service` | `brain:read`, `brain:write`, `memory:read`, `trace:write` |
| **Worker → Brain** | `worker-brain-service` | `brain:read`, `brain:write`, `memory:read`, `memory:write`, `trace:write` |
| **View → Brain** | `view-brain-service` | `brain:read`, `memory:read`, `trace:read` |
| **Zero → Brain** | `zero-brain-service` | `trace:write` |
| **Router → Zero** | _(inline)_ | `zero:*` |
| **NSZU → Router** | _(from config)_ | `router:invoke`, `dispatcher:execute`, `tools:register` |

---

## Dynamic Permission Builders

For dynamic permissions (e.g. specific tools or graphs):

```python
from contextcore.permissions import Permissions

# Specific tool
Permissions.tool("execute_sql")          # → "tool:execute_sql"
Permissions.tool("sql", "read")          # → "tool:sql:read"

# Specific graph
Permissions.graph("rag_retrieval")       # → "graph:rag_retrieval"

# Project-specific registration
Permissions.register("nszu")             # → "tools:register:nszu"

# Generic service permission
Permissions.service("brain", "read")     # → "brain:read"
```

---

## Tenant Isolation

Tokens can be scoped to specific tenants:

```python
token = ContextToken(
    token_id="...",
    permissions=("brain:read",),
    allowed_tenants=("tenant-1", "tenant-2"),  # Can only access these
)
```

- **Empty `allowed_tenants`** = admin (can access ALL tenants)
- **Non-empty** = scoped to listed tenants only

The interceptor checks `can_access_tenant()` when tenant context is available.

---

## User Namespaces

`UserNamespace` defines access tiers that map to default permission sets:

| Tier | Description |
|---|---|
| `default` | Anonymous / unauthenticated |
| `free` | Free tier users |
| `pro` | Paid users |
| `admin` | Tenant administrators |
| `system` | Internal service-to-service |
