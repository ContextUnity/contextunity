# Project Identity, Tenant Scope, and Registration

Authoritative contract for **project_id**, **allowed_tenants**, federated tools, Redis persistence, and RegisterManifest.

Migration checklist: see [manifest-v1alpha8-migration.md](./manifest-v1alpha8-migration.md).

**Router layout & import rules:** [router-architecture.md](./router-architecture.md) · **Agent checklist:** [services/router/AGENTS.md](../../services/router/AGENTS.md)

## Terminology

| Concept | Meaning | Storage key |
|---------|---------|-------------|
| **project_id** | Stable identity of a consumer project (`manifest.project.id`). Owner of registration. Keys in-memory maps, graph registry, BiDi stream routing. | `router:registrations:{project_id}` |
| **allowed_tenants** | Security scope set — who may act within this project. Never a single implicit tenant when multiple are declared. | Bundle field + SDK identity |
| **tenant (security scope)** | One member of `allowed_tenants`. Used in tokens, Shield paths, Brain indexing — not for ownership. | Token `allowed_tenants` |

**Rule:** `project_id` ≠ tenant. Do not derive `project_id` from `token.allowed_tenants[0]`.

## Manifest (v1alpha8)

### Project section

```yaml
project:
  id: example-project
  name: Example Project
  allowed_tenants: [tenant-a, tenant-a-staging]  # omit for single-tenant default [project.id]
```

Resolution (`resolve_project_allowed_tenants`):

1. Non-empty `allowed_tenants` → use as-is
2. Else → `[project.id]`

### Federated tools (graph-scoped)

Federated tools are declared **per graph**, not at project bundle root:

- Each graph may define `config.federated_tools[]` with `graph_key`
- `ArtifactGenerator` emits those graph-scoped entries from explicit `federated:*` node bindings
- Router uses `config.federated_tools[]` as the BiDi stream allowlist at **RegisterManifest** time
- Platform tools are Router-side bindings and are not included in `config.federated_tools[]`
- RegisterManifest rejects root-level `bundle.tools[]`

Explicit `federated:*` bindings in node `tool_binding` / `tools` drive this list.
Toolkit declarations belong to the graph; an agent node lists its allowed tools explicitly as
`federated:<snake_case_name>` references. Router rejects toolkit declarations on agent nodes.

Federated tool nodes accept `config.state_input_mapping` to map tool argument names to state keys.
A dotted key such as `final_output.updates` reads a nested object field; a missing key resolves to
`None`. `state_input_fields` reads same-named top-level or dynamic state keys when no mapping is
provided.

## SDK identity

```python
set_project_identity(
    project_id="example-project",
    allowed_tenants=("tenant-a", "tenant-a-staging"),  # full set, never [0] only
)
get_allowed_tenants()  # use for bootstrap tokens
get_tenant_id()        # sole tenant only; empty or multi-tenant identity fails closed
```

Bootstrap `RegisterManifest` token MUST include **all** bundle `allowed_tenants`.

## RegisterManifest flow

1. Validate bundle; require `project_id`
2. Resolve strict non-empty `allowed_tenants`; stale bundles without it fail closed
3. Auth: `require_token_covers_allowed_tenants` — token must include every bundle tenant (or admin empty scope)
4. Auth: `authorize(..., registration_project_id=project_id)` — no single `tenant_id` pick
5. Hash idempotency: if bundle hash matches Redis → restore in-memory graph/tool state if needed and skip compile
6. Full path: validate graphs/tools → register in-memory → `router:registrations:{id}` with embedded hash
7. ToolExecutorStream uses verified gRPC token metadata plus `ready {project_id, tools}` checks

## Redis layout

### Source of truth (registration)

| Key | Content |
|-----|---------|
| `router:registrations:{project_id}` | Full registration bundle JSON |
| `router:registrations:{project_id}:hash` | SHA-256 of bundle (secrets excluded) |

Router startup: `restore_registrations()` in `service/mixins/persistence.py` rebuilds in-memory graphs/tools from `router:registrations:{project_id}` via `service/registration_redis.py` and `service/registration_projection.py`.

**Source map:** Redis I/O → `service/registration_redis.py`; projection → `service/registration_projection.py`; RegisterManifest handler → `service/mixins/registration.py`; startup restore → `service/mixins/persistence.py`; stream/execute → `service/mixins/execution/`. See [router-architecture.md](./router-architecture.md#import-boundaries) and [services/router/AGENTS.md](../../services/router/AGENTS.md).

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

## Invariants checklist

- [x] No `tenant_id or project_id` fallbacks in registration
- [x] No `owner_tenant` in new Redis records
- [x] Token carries full `allowed_tenants`
- [x] Federated tools scoped per graph in bundle
- [x] Hash-match path restores in-memory state if empty
- [x] Atomic registration Redis writes
