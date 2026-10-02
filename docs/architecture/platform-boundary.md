---
title: "Shared Platform and Extension Boundaries"
doc_type: architecture
---

# Shared Platform and Extension Boundaries

The repository separates shared platform contracts, service-owned runtime
behavior, and optional domain extensions.

## Package ownership

Shared libraries live under `packages/`, service implementations under
`services/`, and domain extensions under `extensions/`. Commerce and RAG
provide domain-specific behavior as extensions; Spatial is present as a
scaffold. Their models and defaults do not become shared Core contracts.

> [!IMPORTANT]
> Invariant: Shared packages and services do not depend on optional extensions
> to provide a platform capability. Extension-specific behavior stays behind
> the owning extension boundary.

## Configuration and tenant data

Reusable platform code does not embed customer names, project tenant IDs,
credentials, deployment URLs, customer prompts, or domain-specific catalog
defaults. Runtime configuration enters through the owning typed configuration
surface; tenant-owned data remains under the owning service's tenant checks.

> [!IMPORTANT]
> Invariant: A package default or caller-supplied business value cannot replace
> configuration ownership or widen the verified tenant scope.

## Change and verification boundary

Keep optional extension imports out of shared packages and services. Keep
domain-specific schemas, migrations, commands, and tests in their owning
extension. Verify dependency direction and the public integration contract
against current source and active tests; this document does not define an
additional runtime hook.

For package and import naming, see [Namespace and package rules](namespace-rules.md).
For extension ownership, see [Extension boundaries](../policy/extensions_boundary.md).
