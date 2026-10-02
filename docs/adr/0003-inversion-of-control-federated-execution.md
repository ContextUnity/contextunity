---
title: "ADR-0003: Inversion of Control / Federated Execution"
doc_type: adr
---

# ADR-0003: Inversion of Control / Federated Execution

## Status
Accepted

## Context
A centralized system holding credentials for all connected client databases or services poses a massive security and liability risk. Furthermore, pushing all data through a central bottleneck restricts scalability and violates trust boundaries.

## Decision
We enforce **Inversion of Control and Federated Execution**. ContextUnity does not take client database credentials. Projects execute federated tools inside their own perimeter and return results to the platform.

## Alternatives considered
* Centralized credential management where ContextUnity directly queries client databases. (Rejected: unacceptable security posture, complex VPC peering requirements).

## Consequences
* We must rely on BiDi (Bidirectional) / federated tool execution.
* ContextToken scoping becomes mandatory for establishing trust boundaries.
* Project-owned handlers execute the actual workloads within their own infrastructure.

## Non-goals
* Managing client infrastructure or deployment of the federated executors.
* Solving P2P networking at the core level (this is deferred to the Network Extension).
