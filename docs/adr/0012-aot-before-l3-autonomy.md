# ADR-0012: AOT before L3+ Autonomy

## Status
Accepted

## Context
As agents gain autonomy (Level 3+), they require the ability to generate code, create workflows, and self-direct across multiple steps. Allowing this without strict, pre-compiled security boundaries invites runaway execution and severe security vulnerabilities.

## Decision
**AOT before L3+ Autonomy**. Higher autonomy requires compiled security boundaries Ahead-Of-Time (AOT). 

## Alternatives considered
* Just-In-Time (JIT) security checking or purely prompt-based guardrails. (Rejected: trivially bypassed by LLMs, not deterministic).

## Consequences
* Task DAGs, swarms, autonomous graph generation, and generated code must pass through strict ContextShield and ContextWorker gates.
* Boundaries must be statically verifiable before execution begins.

## Non-goals
* Preventing agents from writing code entirely (they can, but it runs in bounded, AOT-verified sandboxes).
