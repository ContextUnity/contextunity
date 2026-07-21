# Manifest v1alpha8 Migration

v1alpha8 freezes the **public** project-manifest contract around typed
`config.{domain}` blocks per service and an opaque `router.graph.*.runtime`
bag for template/executor-specific keys. Its accepted in-version correction
retires the legacy `pipeline.*`, top-level `router.policy`, and intermediate
`router.config.policy` wrappers. Router domains live directly under
`router.config`; tracing lives under `observability.tracing`.

## Active schema

- `apiVersion: "contextunity/v1alpha8"` is the only accepted manifest version.
- v1alpha7 manifests are no longer accepted at normal manifest load/bootstrap.
- The v1alpha8 contract is owned by Core (`packages/core/src/contextunity/core/manifest/`).
- Active plan: `planner/plans/active/H-platform-manifest-v1alpha8-config-shape.md`.
- Config authority: [ADR-0002](../adr/0002-manifest-first-architecture.md).
- Path/status inventory:
  `planner/plans/active/H-platform-manifest-v1alpha8-config-shape.md#manifest-path-inventory`.

## Configuration authority

v1alpha8 manifest values are C1 project configuration. Typed
`router.graph.<id>.config` values are C2 graph overrides, and an explicitly
declared typed node override is C3. C0 is deployment/operator configuration.
These configuration-authority labels are separate from the L0–L4 data/type
boundaries used while loading and compiling the manifest.

There is no generic C0→C3 dictionary merge. Each typed domain has a service-owned
resolver and one of the policies defined in ADR-0002 (`override/inherit`,
`hard-deny`, `intersection`, `cap/min`, or `C0-only`). Unknown keys in typed
`config` blocks fail closed. A schema field is not complete until a production
caller consumes its resolved value and precedence/reject paths are tested.

## Manifest Changes (v1alpha7 → v1alpha8)

| v1alpha7 | v1alpha8 |
|----------|----------|
| `apiVersion: contextunity/v1alpha7` | `apiVersion: contextunity/v1alpha8` |
| `router.policy.models` / `router.config.policy.models` | `router.config.models` |
| `router.policy.allowed_tools` / `router.config.policy.allowed_tools` | `router.config.tools` |
| `router.policy.prompts_ref` / `router.config.policy.prompts_ref` | `router.config.prompts` |
| `router.policy.langfuse`, `router.config.policy.langfuse`, or `observability.tracing.legacy_langfuse` | Rejected; use `observability.tracing.transport: exporter_profile` for OTLP or `disabled` |
| `graph.config.pipeline.memory` | `router.graph.<id>.config.memory.inject` |
| `graph.config.pipeline.memory_depth` | `router.graph.<id>.config.memory.depth` |
| `graph.config.pipeline.auto_extract` | `router.graph.<id>.config.memory.auto_extract` |
| `graph.config.pipeline.synapse_lookup` | `router.graph.<id>.config.memory.synapse_lookup` |
| Mixed typed + opaque keys under `graph.config` | `graph.config` typed (`extra="forbid"`); opaque keys live under `graph.runtime` |
| Implicit per-service sections (`brain:`, `worker:`, `shield:`) without uniform shape | Typed `services.<name>.config` wrappers (`brain.config`, `worker.config`, `shield.config`) |

## Manifest shape (v1alpha8)

```yaml
apiVersion: contextunity/v1alpha8
project:
  id: example-project
  name: Example Project
services:
  router: { enabled: true }
  brain: { enabled: true }
  shield: { enabled: true }
router:
  config:
    models:
      llm:
        pinned_model: openai/gpt-5-mini
        secret_ref: CU_ROUTER_DEFAULT_MODEL_KEY
    tools:
      allowed: [brain:query]
    prompts:
      ref: prompts/default.yaml
    memory:
      inject: false
      auto_extract:
        enabled: false
        # Optional project default; otherwise Router models.default_llm is used.
        extraction_model: openai/gpt-5-mini
  graph:
    analytics:
      nodes: [...]
      edges: [...]
      config:
        max_retries: 2
      runtime:           # opaque template/executor bag — not a public config domain
        legacy_keys: ...
observability:
  tracing:
    transport: disabled
    sample_ratio: 1.0
    model_io:
      capture: disabled
      failure_policy: required
      lifecycle_profile_id: trace-artifacts-standard
      external_projection: none
```

Notes:

- `router.config.models`, `tools`, and `prompts` are independent typed C1
  domains. The current implementation's `router.config.policy` wrapper is
  explicit migration debt and must not be copied into new canonical examples.
- `router.config.memory` is the public v1alpha8 memory domain.
  `pipeline.*` is internal compiler/template cleanup only and **never** belongs
  in a project manifest.
- `router.graph.<id>.config.memory` provides per-graph overrides for
  `inject` / `depth` / `synapse_*` / `auto_extract`.
- `router.config.memory.auto_extract.extraction_model` and its graph override
  must be executable `provider/model` references. Logical catalog aliases and
  test doubles are rejected during manifest/config validation.
- `router.graph.<id>.runtime` is an opaque bag for template/executor-specific
  keys; it is outside C0–C3 and is not a stable public config domain. It cannot
  carry secrets, permissions, tenant grants, or rejected typed config aliases.
- Registration bundles remain the only place where v1alpha7-derived
  `project_id` + `allowed_tenants` state lives at runtime (Redis key
  `router:registrations:{project_id}`).

## Tenant binding request and registration

- `project.allowed_tenants` resolution (`resolve_project_allowed_tenants`):
  1. Non-empty `allowed_tenants` → compile as the requested tenant bindings
  2. Else → `[project.id]`
- For single-tenant projects, omit `allowed_tenants` and the SDK resolves it
  to `[project.id]` as a request, not an authorization grant.
- For multi-tenant projects, declare the requested bindings explicitly.
- Registration and execution intersect this C1 request with authenticated
  project identity, operator assignment, Shield policy, and token/session
  capabilities. A manifest entry never grants tenant access by itself.
- RegisterManifest rejects root-level `bundle.tools[]`; federated tools come
  from per-graph `federated:*` bindings.

## Runtime key material

- No-Shield bootstrap and prompt-integrity verification use `CU_PLATFORM_SECRET`.
- Shield-enabled projects publish canonical prompts to Shield; Router fetches
  them at execution time and verifies `prompt_version`.
- LLM provider keys come from provider env/config or Shield secrets.
- Ed25519 session token verification fetches public keys from Shield.
- Router/auth key material comes from env or Shield.

## Migration rule

No public v1alpha7 compatibility loader and no CLI migration command.

- Runtime/bootstrap accepts only `apiVersion: contextunity/v1alpha8`.
- v1alpha7 manifests are migrated manually in-repo because the active set is
  small (see "Active workspace status" below).
- `pipeline` is not accepted in public project manifests.
- If the compiler needs a short-lived internal alias while templates are
  cleaned up, that alias is internal-only and must not make v1alpha7 project
  manifests valid.

## Workspace migration check

- `extensions/commerce/contextunity.project.yaml`: v1alpha8.
- `extensions/rag/contextunity.project.yaml`: v1alpha8.
- `packages/core/src/contextunity/core/manifest/examples/contextunity.project.yaml`:
  v1alpha8 (golden example).
- Any project manifest outside the core and extension examples must be checked
  directly before deployment. Client/project names and deployment paths do not
  belong in this public contract reference.

## Project redeploy

Required before app redeploy:

- Router/core deployed with v1alpha8-capable code.
- `CU_PLATFORM_SECRET` present for no-Shield, or `CU_PROJECT_SECRET` plus
  Shield configuration for project bootstrap.
- Shield project already provisioned if using Shield session tokens/secrets.
- `services.shield.enabled: true` present in the manifest when prompts are
  Shield-backed.
- Project manifests on `apiVersion: contextunity/v1alpha8`.

No manual Redis purge is required for normal redeploy. On app restart, SDK
bootstrap sends the current manifest hash; if the Router has an older hash, it
runs full RegisterManifest and writes `router:registrations:{project_id}`,
and `:hash` atomically. ToolExecutorStream authentication uses the project
gRPC token plus `ready {project_id, tools}` validation.

Run the project-owned Shield provisioning step only when project permissions or
Shield-side registration changed. Manifest schema migration alone does not
grant or modify Shield permissions.
