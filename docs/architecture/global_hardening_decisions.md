---
title: "Current Security and Architecture Boundaries"
doc_type: architecture
---

# Current Security and Architecture Boundaries

This page summarizes boundaries that the current service contracts enforce. A design decision or configuration field alone is not evidence that a runtime path exists.

## Authentication and authorization

Service handlers use verified token context and enforce their RPC permission and resource scope before protected work. Permission strings and builders are owned by `contextunity.core.permissions`; service interception is owned by `contextunity.core.security`.

> [!IMPORTANT]
> Invariant: A caller-supplied tenant, project, or resource identifier cannot widen the authority carried by its verified token.

See [ContextUnity Security Model](security-model.md), [Project and tenant registration](project-tenant-registration.md), and [ADR-0017](../adr/0017-auth-runtime-postures-and-signed-project-binding.md).

## Service ownership

Brain owns its tenant-scoped memory, conversation, trace, CellEdge, and UDB records. Router owns graph execution and its bounded run evidence. Worker owns workflow execution. Shield owns project key operations, secret access checks, firewall decisions, and typed execution trace artifact protection.

> [!IMPORTANT]
> Invariant: A service does not become the durable owner of another service's record through a UI, telemetry stream, or cross-service reference.

See [ADR-0014](../adr/0014-execution-trace-udb-observability-boundary.md), [ContextShield Service Architecture](shield-service.md), and [Type and contract boundaries](type-boundaries.md).

## Shield protection and configuration

Shield's `Encrypt` and `Decrypt` RPCs protect typed execution trace artifacts. They require a verified tenant and an exact project-bound token. Outside dev mode, Shield requires `SHIELD_MASTER_KEY` to encrypt project private keys at rest.

The secret backend factory implements `env` and `sqlite`. Configuration values for PostgreSQL and Vault do not make those backends available; selecting either currently fails.

> [!IMPORTANT]
> Invariant: When the trace artifact protector is unavailable, Shield fails the protection request and withholds the artifact.

## External object storage status

[ADR-0015](../adr/0015-encrypted-external-object-offload.md) records the design boundary for general-purpose external object offload. The current source has no general-purpose placement caller or reference contract. Worker's `S3TraceArtifactArchive` places protected execution trace artifacts through their separate typed lifecycle.
