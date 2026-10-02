---
title: "Project Manifest v1alpha8 Contract"
doc_type: architecture
---

# Project Manifest v1alpha8 Contract

The Core manifest models under
`packages/core/src/contextunity/core/manifest/` define the project contract.
The [Core example](../../packages/core/src/contextunity/core/manifest/examples/contextunity.project.yaml)
shows a complete current manifest. Use `apiVersion: contextunity/v1alpha8`.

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

### Policy and model source

`RouterSection` requires `RouterConfigSection` at `router.config`.
`RouterConfigSection.policy` is required and contains `RouterPolicy`.
`RouterPolicy` accepts `allowed_tools`, `prompts_ref`, and exactly one of
`models_ref` or `models`. The model validator rejects both or neither model
source. The [Core example](../../packages/core/src/contextunity/core/manifest/examples/contextunity.project.yaml)
uses `router.config.policy.models.llm.default`.

> [!IMPORTANT]
> Invariant: `RouterConfigSection.policy` is required; model selection and
> allowed tools belong in its typed `RouterPolicy` block.

### Additional domains and graph runtime

Optional project blocks include `router.config.memory`,
`router.config.conductor`, and `router.config.verdict`. Platform-tool settings
belong in the bound node's typed `config.tool_config` and are validated by that
tool's registered schema. Commerce Jev classification keeps its bounded
instructions, `classification_request` input key, and `classification_result`
output key on the `platform:jev_classify` node. A graph's typed `config.memory`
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

The manifest loader accepts `contextunity/v1alpha8`. Check each deployed
manifest against the Core example and current models before bootstrap. The
no-Shield bootstrap and prompt-integrity path uses `CU_PLATFORM_SECRET`;
Shield-backed projects set `services.shield.enabled: true` and provision
Shield before bootstrap. Registration does not itself grant Shield permissions.
