# Manifest v1alpha7 Migration

v1alpha7 makes project identity explicit and stores Router registration state
only in `router:registrations:*`.

## Manifest Changes

- Set `apiVersion: "contextunity/v1alpha7"`.
- Remove `project.tenant` for single-tenant projects. The SDK resolves
  `allowed_tenants` to `[project.id]`.
- Declare `project.allowed_tenants` only for real multi-tenant projects.
- Do not declare root-level `router.tools`.
- Project-side stream tools are discovered from graph-scoped `federated:*`
  references and emitted as `graph[*].config.federated_tools[]`.
- Platform tools are Router-side bindings; they stay in node `tool_binding` /
  `tools` and are not part of the project stream allowlist.
- Template graphs must use `template: "yaml:<template_name>"` and configure
  template nodes through `overrides`; inline graphs use `nodes`/`edges` and no
  `template`.
- `services` supports platform service enablement only. Domain overlays such as
  `commerce:` are top-level config sections, not `services.commerce`.

## Runtime Key Material

- OSS bootstrap and prompt-integrity verification use `CU_PROJECT_SECRET`.
- Shield-enabled projects publish canonical prompts to Shield; Router fetches them at execution time and verifies `prompt_version`.
- LLM provider keys come from provider env/config or Shield secrets.
- Ed25519 session token verification fetches public keys from Shield.
- Router/auth key material comes from env or Shield.

## Current Workspace Status

- `projects/nszu/contextunity.project.yaml`: v1alpha7.
- `projects/traverse/contextunity.project.yaml`: v1alpha7 commerce overlay.
- `projects/pinkpony/contextunity.project.yaml`: v1alpha7 inline graphs.
- `contextunity/extensions/rag/contextunity.project.yaml`: v1alpha7.
- `contextunity/extensions/commerce/contextunity.project.yaml`: v1alpha7.
- `projects/tagrai` and `projects/contextpm` are legacy/inactive and are not part
  of the active migration set.

## Stage Redeploy

For NSZU stage, `projects/nszu/deploy/ansible/deploy.sh deploy` runs local tests,
syncs code, and restarts `contextmed`/`contextmed-huey`. It does not purge Router
Redis or run Shield registration automatically.

Required before app redeploy:

- Router/core deployed with v1alpha7 code.
- `CU_PROJECT_SECRET` present in the app env.
- Shield project already provisioned if using Shield session tokens/secrets.
- `services.shield.enabled: true` present in the manifest when prompts are Shield-backed.

No manual Redis purge is required for normal redeploy. On app restart, SDK
bootstrap sends the current manifest hash; if the Router has an older hash, it
runs full RegisterManifest and writes `router:registrations:{project_id}`,
and `:hash` atomically. ToolExecutorStream authentication uses the project gRPC
token plus `ready {project_id, tools}` validation.

Run `deploy.sh shield_register_project` only when project Shield permissions or
Shield-side project provisioning changed. This manifest migration does not
change NSZU Shield permissions.
