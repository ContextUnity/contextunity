# Project Identity, Tenant Scope, and Registration

Authoritative contract for **project_id**, **allowed_tenants**, federated tools, Redis persistence, and RegisterManifest.

**Router layout & import rules:** [router-architecture.md](./router-architecture.md) · **Agent checklist:** [services/router/AGENTS.md](../../services/router/AGENTS.md)

## Terminology

| Concept | Meaning | Storage key |
|---------|---------|-------------|
| **project_id** | Stable identity of a consumer project (`manifest.project.id`). Owner of registration. Keys in-memory maps, graph registry, BiDi stream routing. | `router:registrations:{project_id}` |
| **allowed_tenants** | Security scope set — who may act within this project. Never a single implicit tenant when multiple are declared. | Bundle field + SDK identity |
| **owner_project** | Discovery legacy field: always equals `project_id`. Not a tenant. | `contextunity:projects:{project_id}` → `owner_project` |
| **tenant (security scope)** | One member of `allowed_tenants`. Used in tokens, Shield paths, Brain indexing — not for ownership. | Token `allowed_tenants` |

**Rule:** `project_id` ≠ tenant. Do not derive `project_id` from `token.allowed_tenants[0]`.

## Manifest (current → v1alpha7)

### Project section

```yaml
project:
  id: nszu
  name: NSZU
  allowed_tenants: [nszu, nszu-staging]   # preferred
  # tenant: nszu                         # legacy; maps to [tenant] if allowed_tenants omitted
```

Resolution (`resolve_project_allowed_tenants`):

1. Non-empty `allowed_tenants` → use as-is
2. Else legacy `tenant` → `[tenant]`
3. Else → `[project.id]`

### Federated tools (graph-scoped)

Federated tools are declared **per graph**, not at project bundle root:

- Each graph may define `config.federated_tools[]` with `graph_key`
- `ArtifactGenerator` aggregates unique tool names into `bundle.tools[]` with `config.graph_keys[]`
- `project_id` for BiDi routing is injected at **RegisterManifest** time, not in the generator

Explicit `federated:*` bindings in node `tool_binding` / `tools` drive this list.

## SDK identity

```python
set_project_identity(
    project_id="nszu",
    allowed_tenants=("nszu", "nszu-staging"),  # full set, never [0] only
)
get_allowed_tenants()  # use for bootstrap tokens
get_tenant_id()        # legacy: first tenant only
```

Bootstrap `RegisterManifest` token MUST include **all** bundle `allowed_tenants`.

## RegisterManifest flow

1. Validate bundle; require `project_id`
2. Resolve `allowed_tenants`; write back to bundle
3. Auth: `require_token_covers_allowed_tenants` — token must include every bundle tenant (or admin empty scope)
4. Auth: `authorize(..., registration_project_id=project_id)` — no single `tenant_id` pick
5. `verify_project_owner(project_id)` — owner is always the project itself
6. Hash idempotency: if `params.hash` matches Redis → refresh stream secret only, skip compile
7. Full path: validate graphs/tools → register in-memory → `router:registrations:{id}` + `:hash`
8. Stream secret → `router:registrations:{id}:stream` (not `contextunity:projects`)

### Legacy discovery write (transitional)

After full registration, Router still writes **HMAC secret + inline API keys** to `contextunity:projects:{project_id}` for `get_project_key()` until SSOT migration completes. **Stream secrets no longer use this path.**

## Redis layout

### Source of truth (registration)

| Key | Content |
|-----|---------|
| `router:registrations:{project_id}` | Full registration bundle JSON |
| `router:registrations:{project_id}:hash` | SHA-256 of bundle (secrets excluded) |
| `router:registrations:{project_id}:stream` | Current BiDi stream auth secret |

Router startup: `restore_registrations()` in `service/mixins/persistence.py` rebuilds in-memory graphs/tools from `router:registrations:{project_id}` via `service/registration_redis.py` and `service/registration_projection.py`.

**Code map:** Redis I/O → `service/registration_redis.py`; projection → `service/registration_projection.py`; RegisterManifest handler → `service/mixins/registration.py`; startup restore → `service/mixins/persistence.py`; stream/execute → `service/mixins/execution/`. See [router-architecture.md](./router-architecture.md#import-boundaries) and [services/router/AGENTS.md](../../services/router/AGENTS.md).

### Legacy (discovery — being phased out)

| Key | Content | Writer |
|-----|---------|--------|
| `contextunity:projects:{project_id}` | `owner_project`, `project_secret`, `api_keys`, `tools` | Router `register_project()` on RegisterManifest |

Consumer projects **do not** write this key directly. It exists for cross-router HMAC lookup and inline secrets fallback.

## Tool binding

- `register_tool(..., allowed_tenants=tuple(bundle.allowed_tenants))`
- `SecureTool.bound_allowed_tenants` — token must intersect this set; on execution the context token is **attenuated** to the intersection (never widened)
- Federated executor: `project_id` from `metadata.project_config.project_id`, never from token

## Runtime tenant narrowing (secure_node / SecureTool)

When manifest declares graph/node `allowed_tenants` overrides:

1. `resolve_effective_allowed_tenants(project → graph → node)` validates each layer ⊆ parent
2. `make_secure_node` calls `TokenBuilder.attenuate(..., allowed_tenants=effective)` — the active context token inside the node carries only the narrowed set
3. Shield secret scopes are granted per effective tenant (not `allowed_tenants[0]`)
4. `SecureTool._prepare_execution` further attenuates to `intersect(token, bound_allowed_tenants)` when the tool has a binding

Admin tokens (empty `allowed_tenants`) adopt the manifest-narrowed scope; they cannot expand beyond graph/node overrides.

## Dispatcher (internal graph)

```
agent (secure_node) → security_guard_node → tools (secure_node) → agent → reflect
```

`security_guard_node` is policy-only (no tool execution). `tools` uses `tools_executor_node` inside `make_secure_node`.

## v1alpha7 (planned)

See `planner/plans/active/H-platform-manifest-v1alpha7-tenant-scope.md`:

- Graph/node `allowed_tenants` override ⊆ project.allowed_tenants
- Remove `contextunity:projects` registration writes; read key material from registration SSOT or Shield only
- Deprecate `project.tenant` field
- Atomic registration Redis writes (Lua / ordered rollback)

## Invariants checklist

- [ ] No `tenant_id or project_id` fallbacks in registration
- [ ] No `owner_tenant` in new Redis records
- [ ] Bootstrap sends manifest `hash`
- [ ] Token carries full `allowed_tenants`
- [ ] Federated tools scoped per graph in bundle
- [ ] Hash-match path restores in-memory state if empty
