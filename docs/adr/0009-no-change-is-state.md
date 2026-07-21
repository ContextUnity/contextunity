# ADR-0009: No-Change is State

## Status
Accepted

## Context
In many systems, if an action produces no new data (e.g., a search returns empty, or a diff yields no changes), the event is silently discarded to save space. However, in an agentic ecosystem, learning that a path yields nothing is crucial intelligence that prevents future agents from repeating the same dead-end actions.

## Decision
**No-Change is State**. Outcomes that result in no new domain data are meaningful evidence and must be recorded as an explicit outcome. Recording the outcome does not imply that the knowledge graph or BrainSynapse Q-values must mutate.

## Alternatives considered
* Silently dropping events that do not mutate domain data. (Rejected: prevents agents from learning negative results).

## Consequences
* Outcomes like `no_evidence_found`, `no_state_change`, `uncertainty_increased`, and `candidate_rejected` are valid and meaningful.
* Relevant non-change outcomes remain explicit in their owning domain record and, for bounded graph runs, the Execution Trace. They enter UDB only when they are comparable recovery evidence for an existing negative path; see ADR-0014.
* BrainSynapses record a failed or empty attempt only when it is valid learning evidence for that action/hypothesis; routine empty polling must not create Q-value noise.

## Non-goals
* Storing massive amounts of completely redundant polling data (e.g., empty heartbeat logs). This applies to active tool executions and queries.
