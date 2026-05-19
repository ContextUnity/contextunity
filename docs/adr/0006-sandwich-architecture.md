# ADR-0006: Sandwich Architecture

## Status
Accepted

## Context
Balancing flexible, non-deterministic agent planning with strict, safe execution is challenging. Mixing these concerns in the same layer leads to agents circumventing security or execution engines becoming too rigid to support emergent planning.

## Decision
We enforce a **Sandwich Architecture**. Creative planning stays "above" the execution line, while deterministic execution and safety stay "below" it.

## Alternatives considered
* Agents having direct, unmediated access to system execution APIs to execute their plans fluidly. (Rejected: catastrophic security and stability risks).
* Hardcoding all workflows so no planning is required. (Rejected: defeats the purpose of an agentic swarm ecosystem).

## Consequences
* ContextRouter and Swarm components are permitted to plan, dream, and be creative.
* ContextWorker, ContextShield, and storage systems must remain tightly bounded, deterministic, and oblivious to creative intent.
* A strict boundary exists where a creative plan is compiled into a deterministic execution graph before hitting the Worker layer.

## Non-goals
* Removing LLMs entirely from the execution layer (LLMs can be used for deterministic extraction, but not open-ended planning at the Worker level).
