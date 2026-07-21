# ADR-0005: Hybrid gRPC + Brain

## Status
Accepted

## Context
Communication between microservices requires distinct channels for distinct purposes. Mixing synchronous fast-path execution with heavy, persistent state management creates bottlenecks and degrades performance.

## Decision
We adopt a **Hybrid gRPC + Brain** communication model. gRPC is reserved for bounded synchronous control and query contracts. ContextBrain owns durable shared memory, provenance, and evidence; large payloads cross service boundaries by a closed reference contract.

Blackboard PassByRef remains inside the trusted Brain boundary. When protected
payload bytes are offloaded to external S3/R2/S3-compatible object storage,
the reference must use the encrypted-external variant defined by
[ADR-0015](0015-encrypted-external-object-offload.md); large plaintext is never
sent through unary ContextUnit RPCs or written directly to the external store.

This is not a claim that Brain owns every service's durable state. ContextWorker owns workflow/execution state, ContextShield owns secret and policy authority, and ContextForge owns its operational presentation state behind their public contracts.

## Alternatives considered
* Using REST/HTTP for everything. (Rejected: too slow, lacks strict proto contracts).
* Pushing all data through gRPC streams, including large memory dumps. (Rejected: clogs the transport layer, limits message sizes, increases latency).

## Consequences
* Do not push large data payloads through unary gRPC; instead, pass closed
  trusted-local or encrypted-external references and resolve them through the
  owning service.
* Do not replace immediate control flow with asynchronous memory writes. Use gRPC for control and Brain for durable cognitive memory/evidence; keep service-local operational state with its owning service.
* Object storage is not another memory authority. The domain owner keeps the
  logical pointer; Shield authorizes cryptography; Worker performs bounded I/O.

## Non-goals
* Replacing gRPC with Kafka/RabbitMQ for standard service-to-service synchronous calls.
* Making Brain a real-time message broker.
