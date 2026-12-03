---
title: "Project Manifest v1alpha10 Contract"
doc_type: architecture
---

# Project Manifest v1alpha10 Contract

The Core manifest models under
`packages/core/src/contextunity/core/manifest/` define the project contract.
The [Core example](../../packages/core/src/contextunity/core/manifest/examples/contextunity.project.yaml)
shows a complete current manifest. Use `apiVersion: contextunity/v1alpha10` and `kind: ContextUnityProject`;
the models also accept `contextunity/v1alpha8`. Every manifest declares `project` and `services`;
`router` is required when `services.router.enabled` is true. Standalone tools under
`router.tools` (`v1alpha10`) are specified in [ADR-0021](../adr/0021-manifest-v1alpha10-standalone-tools-and-direct-execution.md)
and [manifest-specification.md](manifest-specification.md).

## Configuration authority

Manifest values are C1 project configuration. Typed
`router.graph.<id>.config` values are C2 graph overrides; declared typed node
overrides are C3. Deployment/operator configuration is C0. Each typed domain
uses its owning resolver and the precedence rule in
[ADR-0002](../adr/0002-manifest-first-architecture.md). Unknown keys in typed
configuration blocks fail validation.

> [!IMPORTANT]
> Invariant: A manifest value requests configuration or tenant access; it
> cannot grant permissions, widen a verified tenant scope, or override a
> deployment-owned security or resource ceiling.

## Router configuration

### Model selection and Router domains

`RouterSection` requires `RouterConfigSection` at `router.config`.
`RouterConfigSection` accepts direct typed `models` or `models_ref`, plus
`allowed_tools`, `prompts_ref`, `memory`, `conductor`, and `verdict`. Exactly
one model source is required: providing both or neither fails validation.
Unknown keys fail validation, including the former `router.config.policy`
wrapper. Move its `models`, `models_ref`, `allowed_tools`, and `prompts_ref`
members directly under `router.config`. The [Core example](../../packages/core/src/contextunity/core/manifest/examples/contextunity.project.yaml)
uses `router.config.models.llm.default`.

> [!IMPORTANT]
> Invariant: model selection and tool/prompt references use typed direct
> `router.config` domains. Generated registration bundles normalize these
> fields into the existing internal `policy` projection consumed by Router;
> that transport shape is not the public manifest schema.

### Additional domains and graph runtime

The public project blocks include `router.config.memory`,
`router.config.conductor`, and `router.config.verdict`. Platform-tool settings
belong in the bound node's typed `config.tool_config` and are validated by that
tool's registered schema. Commerce classification keeps its bounded
instructions, `classification_request` input key, and `classification_result`
output key on the `platform:classify` node. A graph's typed `config.memory`
provides memory overrides. Its separate `runtime` bag holds template or
executor parameters and is not a public configuration authority.

> [!IMPORTANT]
> Invariant: Do not use `router.graph.<id>.runtime` as a source of secrets,
> permissions, or tenant grants.

`RouterGraph._runtime_must_be_json_object` validates the bag's JSON shape; it
does not implement a general semantic ban on security-related key names.

## Tenant binding

`resolve_project_allowed_tenants` uses explicit, nonempty
`project.allowed_tenants`; otherwise it requests `[project.id]`. Registration
and execution check that request against authenticated project identity,
operator assignment, Shield policy when enabled, and token or session scope.
See [project and tenant registration](project-tenant-registration.md).

## Deployment use

The manifest loader accepts `contextunity/v1alpha10` and `contextunity/v1alpha8`. Check each deployed
manifest against the Core example and current models before bootstrap
(`contextunity router validate --manifest <path>`). The
no-Shield bootstrap and prompt-integrity path uses `CU_PLATFORM_SECRET`;
Shield-backed projects set `services.shield.enabled: true` and provision
Shield before bootstrap. Registration does not itself grant Shield permissions.
