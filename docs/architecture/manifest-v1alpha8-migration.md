# Manifest v1alpha8 Migration

v1alpha8 freezes the **public** project-manifest contract around typed
`config.{domain}` blocks per service and an opaque `router.graph.*.runtime`
bag for template/executor-specific keys. It retires the legacy `pipeline.*`
alias and the top-level `router.policy` shape in favor of `router.config.policy`.

## Active schema

- `apiVersion: "contextunity/v1alpha8"` is the only accepted manifest version.
- v1alpha7 manifests are no longer accepted at normal manifest load/bootstrap.
- The v1alpha8 contract is owned by Core (`packages/core/src/contextunity/core/manifest/`).
- Active plan: `planner/plans/active/H-platform-manifest-v1alpha8-config-shape.md`.
- Block registry: `planner/roadmap/manifest-config-registry.md`.

## Manifest Changes (v1alpha7 → v1alpha8)

| v1alpha7 | v1alpha8 |
|----------|----------|
| `apiVersion: contextunity/v1alpha7` | `apiVersion: contextunity/v1alpha8` |
| `router.policy` | `router.config.policy` |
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
  id: nszu
  name: NSZU
services:
  router: { enabled: true }
  brain: { enabled: true }
  shield: { enabled: true }
router:
  config:
    policy:
      models:
        llm:
          default: openai/gpt-5-mini
          secret_ref: CU_ROUTER_DEFAULT_MODEL_KEY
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
```

Notes:

- `router.config.policy` is required (was `router.policy`).
- `router.config.memory` is the public v1alpha8 memory domain.
  `pipeline.*` is internal compiler/template cleanup only and **never** belongs
  in a project manifest.
- `router.graph.<id>.config.memory` provides per-graph overrides for
  `inject` / `depth` / `synapse_*` / `auto_extract`.
- `router.config.memory.auto_extract.extraction_model` and its graph override
  must be executable `provider/model` references. Logical catalog aliases and
  test doubles are rejected during manifest/config validation.
- `router.graph.<id>.runtime` is an opaque bag for template/executor-specific
  keys; it is not a stable public config domain.
- Registration bundles remain the only place where v1alpha7-derived
  `project_id` + `allowed_tenants` state lives at runtime (Redis key
  `router:registrations:{project_id}`).

## Tenant scope and registration

- `project.allowed_tenants` resolution (`resolve_project_allowed_tenants`):
  1. Non-empty `allowed_tenants` → use as-is
  2. Else → `[project.id]`
- For single-tenant projects, omit `allowed_tenants` and the SDK resolves it
  to `[project.id]`.
- For multi-tenant projects, declare `allowed_tenants` explicitly.
- RegisterManifest rejects root-level `bundle.tools[]`; federated tools come
  from per-graph `federated:*` bindings.

## Runtime key material

- OSS bootstrap and prompt-integrity verification use `CU_PROJECT_SECRET`.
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

## Active workspace status

- `extensions/commerce/contextunity.project.yaml`: v1alpha8.
- `extensions/rag/contextunity.project.yaml`: v1alpha8.
- `packages/core/src/contextunity/core/manifest/examples/contextunity.project.yaml`:
  v1alpha8 (golden example).
- Legacy v1alpha7 manifests still in flight (manual migration):
  - `projects/nszu/contextunity.project.yaml`
  - `projects/traverse/contextunity.project.yaml`
  - `projects/pinkpony/contextunity.project.yaml`
- `projects/tagrai` and `projects/contextpm` are legacy/inactive and are not
  part of the active migration set.

## Stage Redeploy

For NSZU stage, `projects/nszu/deploy/ansible/deploy.sh deploy` runs local
tests, syncs code, and restarts `contextmed`/`contextmed-huey`. It does not
purge Router Redis or run Shield registration automatically.

Required before app redeploy:

- Router/core deployed with v1alpha8-capable code.
- `CU_PROJECT_SECRET` present in the app env.
- Shield project already provisioned if using Shield session tokens/secrets.
- `services.shield.enabled: true` present in the manifest when prompts are
  Shield-backed.
- Project manifests on `apiVersion: contextunity/v1alpha8`.

No manual Redis purge is required for normal redeploy. On app restart, SDK
bootstrap sends the current manifest hash; if the Router has an older hash, it
runs full RegisterManifest and writes `router:registrations:{project_id}`,
and `:hash` atomically. ToolExecutorStream authentication uses the project
gRPC token plus `ready {project_id, tools}` validation.

Run `deploy.sh shield_register_project` only when project Shield permissions
or Shield-side project provisioning changed. This manifest migration does
not change NSZU Shield permissions.
