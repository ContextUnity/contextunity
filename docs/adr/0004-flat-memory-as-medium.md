# ADR-0004: Flat Memory as Medium

## Status
Accepted

## Context
Agents often treat memory as a peripheral—calling a specific "save" or "load" tool when they deem it necessary. This leads to fragmented context, missed insights, and a reliance on the agent's explicit decision to remember something.

## Decision
**Flat Memory is the Medium**. Memory is not a manual tool call; it is the shared medium in which agents operate natively. 

"Flat" describes the shared cognitive medium and canonical provenance model, not a requirement that every access path use one physical table or ignore derived structure. CellEdges, BrainEngrams, and regeneratable Engram Views may organize and compile that medium while BrainCells and evidence remain auditable sources.

## Alternatives considered
* Explicit "MemorySave" and "MemorySearch" tools exposed to agents as their only memory interface. (Rejected: relies too heavily on agent planning capabilities, creates friction in continuity).

## Consequences
* PassByRef, Blackboard, and BrainSynapse lookup must be baked into the core execution loops.
* Compiler auto-injection of memory context starts early in the pipeline and follows the bounded compiled/graph retrieval policy from ADR-0010 and ADR-0011.
* Agents passively accumulate and utilize memory through their environment rather than explicitly managing the storage layer. This does not make every node value or Trace record cognitive memory: [ADR-0018](0018-execution-evidence-and-memory-formation.md) requires an explicit typed Conversation History, ingestion, auto-extract or governed-promotion path before BrainCell formation.
* Flat Memory fields are not blanket-encrypted merely to exercise a crypto
  surface. [ADR-0015](0015-encrypted-external-object-offload.md) requires
  application-level encryption when protected payload bytes leave the trusted
  storage boundary for external object storage.

### Blackboard boundary

The ContextUnity **Blackboard** must not be confused with the classical
Blackboard System from symbolic multi-agent research. In that architecture,
specialist agents watch a shared problem state, decide when they can contribute,
and incrementally modify a common solution; the blackboard is therefore both a
knowledge workspace and a coordination mechanism.

ContextUnity uses a bounded storage/transport meaning: Blackboard is a
tenant-scoped, TTL-managed hot store for transient payloads and PassByRef UUIDs.
It participates in graph-owned coordination by holding the payload referenced by
a closed `GraphContribution`, but it does not own the live coordination state.
ContextRouter graph/DAG state owns the typed `CoordinationFrame`: expected
contribution slots, received refs, missing slots, attempts, and the fan-in
decision. Producers pass refs explicitly; they do not scan, watch, subscribe to,
or discover work through Blackboard.

This split makes Blackboard useful to parallel graph nodes without turning it
into a scheduler. It does not select the next agent, advertise work, merge
hypotheses, store durable knowledge, authorize execution, or become a generic
event ledger. BrainCells, CellEdges, BrainSynapses and BrainEngrams own durable
cognitive material; Execution Trace owns the bounded completed journey; UDB
owns actionable negative experience. A classical multi-round Blackboard
controller with revisions and hypothesis arbitration is a separately deferred
Router pattern, not a baseline Blackboard storage capability.

This distinction follows the symbolic-versus-neural coordination taxonomy in
the 2025 [Agentic AI survey](https://arxiv.org/html/2510.25445v1), while keeping
ContextUnity's product semantics authoritative.

## Non-goals
* Creating a monolithic, unindexed dump of all text (Memory is flat but highly structured via graph/edges).
* Eliminating all explicit semantic search (search is still available, but contextual memory is injected passively).
* Implementing a classical opportunistic Blackboard scheduler or shared
  hypothesis-solving engine.
* Adding Blackboard scan/watch/subscription, compare-and-set, lease, task-queue,
  or durable checkpoint semantics merely to support graph fan-out/fan-in.
* Defining external object-storage encryption, key epochs, or rotation; those
  belong to ADR-0015.
