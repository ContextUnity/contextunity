# ADR-0004: Flat Memory as Medium

## Status
Accepted

## Context
Agents often treat memory as a peripheral—calling a specific "save" or "load" tool when they deem it necessary. This leads to fragmented context, missed insights, and a reliance on the agent's explicit decision to remember something.

## Decision
**Flat Memory is the Medium**. Memory is not a manual tool call; it is the shared medium in which agents operate natively. 

## Alternatives considered
* Explicit "MemorySave" and "MemorySearch" tools exposed to agents as their only memory interface. (Rejected: relies too heavily on agent planning capabilities, creates friction in continuity).

## Consequences
* PassByRef, Blackboard, and BrainSynapse lookup must be baked into the core execution loops.
* Compiler auto-injection of memory context starts early in the pipeline.
* Agents passively accumulate and utilize memory through their environment rather than explicitly managing the storage layer.

## Non-goals
* Creating a monolithic, unindexed dump of all text (Memory is flat but highly structured via graph/edges).
* Eliminating all explicit semantic search (search is still available, but contextual memory is injected passively).
