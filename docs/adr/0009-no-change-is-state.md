---
title: "ADR-0009: No-Change is State"
doc_type: adr
---

# ADR-0009: No-Change is State

## Status
Accepted

## Context
Empty search results and unchanged diffs give agents useful evidence about a
path they have already explored. Recording those outcomes helps later agents
avoid repeating the same work.

## Decision
**No-Change is State**. Outcomes that result in no new domain data are meaningful evidence and must be recorded as an explicit outcome. Recording the outcome does not imply that the knowledge graph or BrainSynapse Q-values must mutate.

## Alternatives considered
* Silently dropping events that do not mutate domain data. (Rejected: prevents agents from learning negative results).

## Consequences
* Phrases such as “no evidence found,” “no state change,” “uncertainty increased,” and “candidate rejected” describe meaningful outcomes; they are examples, not a shared enum.
* Relevant non-change outcomes remain explicit in their owning domain record and, for bounded graph runs, the Execution Trace. They enter UDB only when they are comparable recovery evidence for an existing negative path; see ADR-0014.
* BrainSynapses record a failed or empty attempt only when it is valid learning evidence for that action/hypothesis; routine empty polling must not create Q-value noise.

## Non-goals
* Storing massive amounts of completely redundant polling data (e.g., empty heartbeat logs). This applies to active tool executions and queries.
