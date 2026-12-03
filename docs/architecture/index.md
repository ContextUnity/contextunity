---
title: "Architecture Index"
doc_type: architecture
---

# Architecture Index

Architecture documentation for ContextUnity. Pages describe current runtime
contracts unless marked otherwise.

## Services and components

- [Router architecture](router-architecture.md)
- [Brain service](brain-service.md)
- [Worker and Temporal runtime](worker-temporal.md)
- [Shield service](shield-service.md)
- [Forge service](forge-service.md)
- [CLI architecture](cli-architecture.md)

## Shared contracts and boundaries

- [Core contracts](core-contracts.md)
- [ContextUnit protocol](contextunit-protocol.md)
- [Type boundaries](type-boundaries.md)
- [Namespace and package rules](namespace-rules.md)
- [Security model](security-model.md)
- [Current security and architecture boundaries](global_hardening_decisions.md)
- [Platform boundary](platform-boundary.md)
- [Local and production parity](local-prod-parity.md)

## Manifest and registration

- [Manifest specification](manifest-specification.md)
- [Manifest v1alpha8 contract](manifest-v1alpha8-migration.md) — v1alpha8 compatibility; the current schema is in the manifest specification.
- [Project and tenant registration](project-tenant-registration.md)

## Brain memory and evidence

- [CellEdge runtime contract](celledge-phase5-handoff.md)
- [Cell source lifecycle](cell-source-lifecycle.md)
- [Document graph enrichment](document-graph-enrichment.md)
- [FinalVerdict and OutcomeObservation](final-verdict-outcome-observations.md)
- [Debug and observability baseline](debug_observability_baseline.md)

## Delivery and quality

- [Delivery readiness](delivery-readiness.md)
- [Architecture review](architecture-review.md)
- [Code quality](code-quality.md)
- [Testing standards](testing-standards.md)

## Authority and agent process

- [Runtime and documentation authority](source_authority.md)
- [The Rescan Rule](rescan_rule.md) — agent procedure before starting a task.

Historical phase evidence lives in [`../audit/`](../audit/) and is not runtime
authority.
