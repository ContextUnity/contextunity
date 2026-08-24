# ADR-0012: AOT before L3+ Autonomy

## Status
Accepted

## Context
As agents gain autonomy (Level 3+), they require the ability to generate code, create workflows, and self-direct across multiple steps. Allowing this without strict, pre-compiled security boundaries invites runaway execution and severe security vulnerabilities.

## Decision
**AOT before L3+ Autonomy**. Higher autonomy requires compiled security boundaries Ahead-Of-Time (AOT).

`L3+` is retained as the historical doctrine label, not as a canonical scalar
configuration field. Autonomy has two independent axes and future contracts
must encode them separately:

| Axis | Closed conceptual values | Meaning |
|------|--------------------------|---------|
| **Generation capability** | `precompiled`, `template_selection`, `graph_composition`, `executable_synthesis` | The most powerful artifact the agent may produce. |
| **Decision authority** | `assistive`, `shared`, `delegated` | Whether the agent only proposes, acts through explicit human/policy checkpoints, or executes inside a pre-authorized bounded domain. |

Generation capability never grants decision authority. An agent may synthesize
an executable artifact only as an assistive proposal, while another agent may
run a precompiled graph in delegated mode. Graph composition and executable
synthesis always require compile/verify gates before promotion or execution;
delegated execution additionally requires bounded capability, budget, deadline,
monitoring, cancellation/override and evidence contracts.

The current manifest must not gain either field until a complete product task
ships contract, resolve, runtime enforcement, operator surface and fail-closed
tests. A single numeric `autonomy_level` is rejected because it conflates the
two axes.

## Alternatives considered
* Just-In-Time (JIT) security checking or purely prompt-based guardrails. (Rejected: trivially bypassed by LLMs, not deterministic).

## Consequences
* L3+ autonomous or agent-generated Task DAGs, swarms, graphs, and generated code must pass through strict ContextShield and ContextWorker gates before promotion or execution.
* Trusted, manifest-compiled deterministic DAGs may exist before autonomous generation is enabled; they do not waive compile-time validation, token checks, or evidence requirements.
* Boundaries must be statically verifiable before execution begins.
* Human review requirements derive from decision authority and risk policy, not
  only from the kind of artifact being generated.
* Execution Trace records the bounded run; Shield/Worker owner records preserve
  policy and execution decisions. An LLM explanation is not proof that a gate
  was enforced.
* Model-generated adaptation candidates also follow the proposal, evaluation,
  promotion, and rollback boundary in [ADR-0006](0006-sandwich-architecture.md);
  generation capability never grants authority to mutate active model state.

## Non-goals
* Preventing agents from writing code entirely (they can, but it runs in bounded, AOT-verified sandboxes).
* Defining a current manifest schema for autonomy; that requires its own
  approved implementation task.
