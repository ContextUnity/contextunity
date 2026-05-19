# ADR-0005: Hybrid gRPC + Brain

## Status
Accepted

## Context
Communication between microservices requires distinct channels for distinct purposes. Mixing synchronous fast-path execution with heavy, persistent state management creates bottlenecks and degrades performance.

## Decision
We adopt a **Hybrid gRPC + Brain** communication model. gRPC is strictly reserved for fast, synchronous communication. ContextBrain handles all persistent, asynchronous memory and heavy state.

## Alternatives considered
* Using REST/HTTP for everything. (Rejected: too slow, lacks strict proto contracts).
* Pushing all data through gRPC streams, including large memory dumps. (Rejected: clogs the transport layer, limits message sizes, increases latency).

## Consequences
* Do not push large data payloads through gRPC; instead, pass references (PassByRef) and resolve them via Brain.
* Do not replace immediate control flow with asynchronous memory writes. Use gRPC for control, Brain for state.

## Non-goals
* Replacing gRPC with Kafka/RabbitMQ for standard service-to-service synchronous calls.
* Making Brain a real-time message broker.
