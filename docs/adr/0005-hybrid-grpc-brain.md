---
title: "ADR-0005: Hybrid gRPC + Brain"
doc_type: adr
---

# ADR-0005: Hybrid gRPC + Brain

## Status
Accepted

## Context
Communication between microservices requires distinct channels for distinct purposes. Mixing synchronous fast-path execution with heavy, persistent state management creates bottlenecks and degrades performance.

## Decision
We adopt a **Hybrid gRPC + Brain** communication model. gRPC is reserved for bounded synchronous control and query contracts. ContextBrain owns durable shared memory, provenance, and evidence; large payloads cross service boundaries by a closed reference contract.

Blackboard pass-by-reference remains inside the trusted Brain boundary. Worker
uses `S3TraceArtifactArchive` for protected execution trace artifacts. The
general-purpose external object placement design in
[ADR-0015](0015-encrypted-external-object-offload.md) has no runtime caller;
large payloads do not become unbounded unary ContextUnit messages.

This is not a claim that Brain owns every service's durable state. ContextWorker owns workflow/execution state, ContextShield owns secret and policy authority, and ContextForge owns its operational presentation state behind their public contracts.

## Alternatives considered
* Using REST/HTTP for everything. (Rejected: too slow, lacks strict proto contracts).
* Pushing all data through gRPC streams, including large memory dumps. (Rejected: clogs the transport layer, limits message sizes, increases latency).

## Consequences
* Do not push unbounded data payloads through unary gRPC. Use the current
  owner-specific reference contracts; general-purpose external object
  references require a production implementation before becoming a runtime
  contract.
* Do not replace immediate control flow with asynchronous memory writes. Use gRPC for control and Brain for durable cognitive memory/evidence; keep service-local operational state with its owning service.
* External object storage is not another memory authority. This remains a
  design boundary under ADR-0015, not a current upload or download path.

## Non-goals
* Replacing gRPC with Kafka/RabbitMQ for standard service-to-service synchronous calls.
* Making Brain a real-time message broker.
