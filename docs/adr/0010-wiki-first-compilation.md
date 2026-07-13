# ADR-0010: Wiki-First Compilation

## Status
Accepted

## Context
Raw memory (BrainCells) contains noise, contradictions, and fragmented facts. Exposing agents directly to raw memory for every query increases token costs, latency, and hallucination risks. We need a way to present consolidated, high-signal knowledge.

## Decision
**Wiki-First Compilation**. Knowledge should be compiled into structured products (BrainEngrams) rather than relying solely on raw semantic search over atomic facts (BrainCells). 

## Alternatives considered
* Pure RAG over raw cells for every query. (Rejected: inefficient, noisy, lacks synthesized consensus).

## Consequences
* Engrams are compiled knowledge products; Cells are raw material.
* Agents should prefer BrainEngram surfaces before falling back to raw cells.
* The Consolidation Cycle (ContextBrain) is responsible for periodically consolidating Cells into Engrams.

## Non-goals
* Deleting raw Cells once an Engram is formed (Cells are retained for provenance and auditability).
