---
id: BKL-BRAIN-003
title: "Agent Session Artifact Ingestion to BrainEngram and MCP Retrieval"
doc_type: backlog
status: planned
services:
  - brain
  - forge
  - core
kind: deferred
priority: medium
problem: "Raw coding-agent session transcripts (e.g., Pi JSONL) are not yet ingested through a host-neutral governed pipeline into canonical BrainCells, BrainSynapses, CellEdges, and curated BrainEngrams."
trigger: "After B-201 governed memory and R-201 BlackboardSticker admission stabilize."
depends_on:
  - B-201
  - R-201
---

# Agent Session Artifact Ingestion to BrainEngram and MCP Retrieval

## Idea Summary

Accept immutable raw coding-agent session artifacts (first adapter: Pi JSONL, host-neutral core contract), preserve raw bytes as protected source evidence, derive canonical BrainCells/BrainSynapses/CellEdges, compile governed BrainEngrams, and expose read-only tenant-scoped retrieval through Forge MCP without inventing a session-specific memory store.
