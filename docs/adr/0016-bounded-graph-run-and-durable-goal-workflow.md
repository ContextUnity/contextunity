# ADR-0016: Bounded GraphRun and Durable GoalWorkflow Are Separate Control Authorities

## Status

Accepted

## Context

ContextUnity needs two different forms of agentic control:

1. a bounded reasoning and execution cycle that plans, acts, observes, verifies,
   and may replan while handling one request; and
2. a durable goal that may span several such executions, survive process
   restarts, wait for human or external-agent input, enforce an aggregate
   budget, and eventually terminate.

Treating both as one generic `ContextLoop` would duplicate lifecycle authority.
Long-lived waits could leak into Router checkpoints, while GraphRun state could
be copied into Worker, Brain, Forge, Blackboard, Execution Trace, or a
protocol-specific task ledger. That would make cancellation, recovery,
idempotency, retention, and local/production runtime parity ambiguous.

Conversely, reducing every long goal to an indefinitely parked Router graph
would couple durable product state to executor checkpoint mechanics and require
a distributed atomic transition between a live Router checkpoint and its
external workflow owner.

## Decision

ContextUnity separates the two control authorities.

### Bounded inner control

Router owns one bounded `GraphRun`. Its resolved `GraphRunControlPolicy`
governs graph cycles or supersteps, progress and stagnation, verifier evidence,
cost/token/time/side-effect limits, replanning, and closed terminal reasons.
Router GraphState and its checkpoint are live execution mechanics for that run,
not a durable multi-run workflow record.

Every `GraphRun` terminates with a typed FinalVerdict and a completed Execution
Trace. Missing verifier evidence cannot become success.

### Durable outer control

WorkerRunner is the only platform candidate to own a future durable
`GoalWorkflow` spanning multiple completed `GraphRun`s. Its product record owns
aggregate attempts and budgets, waiting-input state, optimistic versioning,
idempotent callbacks, cancellation, deadline, restart recovery, and the final
goal outcome.

The default continuation model is:

```text
Worker GoalWorkflow attempt N
  -> Router executes one bounded GraphRun
  -> GraphRun terminates with FinalVerdict + Execution Trace
  -> Worker records immutable result/evidence references
  -> complete | start attempt N+1 | wait for typed input | fail/cancel
```

While waiting, no Router graph remains live. An authorized, versioned, and
idempotent callback updates the Worker-owned record and may start a new bounded
`GraphRun` from immutable continuation and evidence references.

Same-`GraphRun` park/resume is not the default platform mechanism. It may be
introduced only by a separate architecture slice that proves a named scenario
cannot preserve its required semantics through terminal continuation and also
proves checkpoint ownership, atomicity, lease/split-brain recovery,
cancellation, security, and PATH L/PATH T parity.

### State and evidence ownership

The separation is mandatory:

| Information | Authority |
|---|---|
| Live state inside one bounded graph | Router GraphState/checkpoint |
| Durable multi-run goal lifecycle | Worker-owned goal/workflow record |
| Completed graph journey | Brain Execution Trace |
| Negative experience and recovery evidence | UDB |
| Large or transient payload | Blackboard/artifact reference owner |
| Independently attributable action/outcome learning | BrainSynapse |
| Stable reusable procedure | Governed BrainEngram/runbook |
| Review and control UI | Forge adapter over owner APIs |

None of the evidence, memory, payload, UI, telemetry, or protocol surfaces may
act as a substitute workflow-state store.

### Control-policy levels

Provider retries, DAG node attempts, GraphRun cycles, and durable goal attempts
are separate policies. A generic `max_retries` field may not silently govern
all four levels. Project policy may narrow operator limits but cannot expand
them.

This ADR accepts the ownership boundary and terminal-continuation default. It
does not claim that `GoalWorkflow`, its public contracts, or its durable store
are implemented. Those remain deferred until a complete architecture slice has
a real caller, store, runtime paths, security gates, failure-path tests, and
local/production parity.

## Alternatives considered

### Wrap every GraphRun in ContextLoop or LoopRun

Rejected. It adds a second lifecycle around ordinary graph execution without a
distinct product owner or caller and encourages duplicated retry, budget, and
terminal semantics.

### Keep a Router graph parked during every human, A2A, or external wait

Rejected as the default. It turns executor checkpoints into long-lived product
state and introduces unnecessary cross-service atomicity and split-brain risk.

### Store durable goal state in Brain, Execution Trace, UDB, or Blackboard

Rejected. These surfaces own cognitive memory/evidence, completed journeys,
negative experience, and payload references respectively; workflow mutation
has different consistency, authorization, retention, and query semantics.

### Let Forge or an A2A protocol own the lifecycle

Rejected. Forge is an adapter and reviewer; A2A is a protocol adapter. Either
may issue typed commands through the owner API but cannot become a second
execution authority.

## Consequences

- Phase 4 can implement and verify bounded agentic loops without waiting for a
  generic durable-loop subsystem.
- Phase 7 Worker run records are prerequisites, not evidence that multi-run
  `GoalWorkflow` already exists.
- Long-running Lab, human-review, and A2A scenarios should first use terminal
  GraphRun continuation through Worker.
- Restarts and recoveries remain observable events as required by ADR-0008;
  continuation may not pretend that a new GraphRun is the same uninterrupted
  run.
- Execution Trace, UDB, telemetry, and domain evidence retain the separate
  authorities established by ADR-0014.
- Public contracts and manifest fields must not be added ahead of a production
  caller and full resolve/runtime/gate/test slice.

## Non-goals

- Defining the exact `GoalWorkflowSpec`, record schema, storage backend, gRPC,
  CLI, or Forge surface.
- Selecting the first product caller or scheduling implementation in a phase.
- Defining A2A identity, discovery, negotiation, artifacts, or task semantics.
- Introducing online self-modification, automatic procedure promotion, or
  automatic LoRA training from every loop iteration.

## Implementation planning

The deferred implementation and promotion criteria live in
`planner/plans/backlog/deferred/H-platform-durable-goal-workflow-resumable-control-state.md`.
