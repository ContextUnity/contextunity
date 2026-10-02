---
title: "ADR-0012: AOT before L3+ Autonomy"
doc_type: adr
---

# ADR-0012: AOT before L3+ Autonomy

## Status
Accepted as a design decision. This ADR does not define a current autonomy
configuration field or claim that a general L3+ enforcement pipeline exists.

## Context
As agents gain autonomy (Level 3+), they require the ability to generate code, create workflows, and self-direct across multiple steps. Allowing this without strict, pre-compiled security boundaries invites runaway execution and severe security vulnerabilities.

## Decision
**AOT before L3+ Autonomy**. Higher autonomy requires compiled security boundaries Ahead-Of-Time (AOT).

“L3+” is retained as the historical doctrine label, not as a canonical scalar
configuration field. Autonomy has two independent axes and future contracts
must encode them separately:

| Axis | Closed conceptual values | Meaning |
|------|--------------------------|---------|
| **Generation capability** | Precompiled artifacts, template selection, graph composition, executable synthesis | The most powerful artifact the agent may produce. These are design categories, not current enum values. |
| **Decision authority** | Assistive, shared, delegated | Whether the agent only proposes, acts through explicit human/policy checkpoints, or executes inside a pre-authorized bounded domain. These are design categories, not current enum values. |

Generation capability never grants decision authority. An agent may synthesize
an executable artifact only as an assistive proposal, while another agent may
run a precompiled graph in delegated mode. Under this decision, graph
composition and executable synthesis require compile/verify gates before
promotion or execution;
delegated execution additionally requires bounded capability, budget, deadline,
monitoring, cancellation/override and evidence contracts.

The current manifest must not gain either field until a complete product task
ships contract, resolve, runtime enforcement, operator surface and fail-closed
tests. The two axes retain separate gates and evidence; a single numeric score
would conflate them.

## Alternatives considered
* Just-In-Time (JIT) security checking or purely prompt-based guardrails. (Rejected: trivially bypassed by LLMs, not deterministic).

## Consequences
* Any future autonomous or agent-generated task DAG, graph, or code-generation
  path must satisfy the approved compile, authorization, execution, and evidence
  gates before promotion or execution. This ADR does not claim that a general
  L3+ pipeline currently exists.
* Trusted, manifest-compiled deterministic DAGs may exist before autonomous generation is enabled; they do not waive compile-time validation, token checks, or evidence requirements.
* Boundaries must be statically verifiable before execution begins.
* Human review requirements derive from decision authority and risk policy, not
  only from the kind of artifact being generated.
* Current bounded runs use the Execution Trace contract. This ADR does not add a
  generic Shield/Worker policy record; an LLM explanation is not proof that a
  gate was enforced.
* Model-generated adaptation candidates also follow the proposal, evaluation,
  promotion, and rollback boundary in [ADR-0006](0006-sandwich-architecture.md);
  generation capability never grants authority to mutate active model state.

## Non-goals
* Prohibiting code generation. Any code-generation implementation still needs
  its own sandbox and enforcement contract.
* Defining a current manifest schema for autonomy; that requires its own
  approved implementation task.
