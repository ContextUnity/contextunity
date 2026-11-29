---
id: BKL-BRAIN-008
title: "Dialectic Retrieval API (Depth Escalation) and Spreading Activation Graph Fallback"
doc_type: backlog
status: planned
services:
  - brain
  - router
  - core
kind: idea
priority: medium
problem: "Current retrieval jumps directly from direct spatial/edge/BM25 steps to vector fallback at a single default depth; complex research queries need iterative depth escalation and multi-hop graph energy propagation without inflating token usage on routine queries."
trigger: "After B-202 ContextRank and R-501 ContextProjection / EngramIndex pinning stabilize in production."
depends_on:
  - B-202
  - R-501
owners:
  - services/brain/src/contextunity/brain/search_cells.py
  - services/router/src/contextunity/router/cortex/
---

# `Dialectic` Retrieval API (Depth Escalation) and `Spreading Activation` Graph Fallback

## Summary

Extend Brain's Graph-First retrieval cascade with two complementary mechanisms:

- **Dialectic Depth Escalation (`shallow` → `standard` → `research`)**: Routine calls start at `shallow` (compiled `EngramIndex` / concise refs) and escalate iteratively to `standard` (expanded `BrainEngram` sections + direct `CellEdges`) or `research` (full provenance `BrainCells` and multi-hop synthesis) only when evidence sufficiency fails.
- **Spreading Activation**: Weighted activation propagation across `cell_edges` (modulated by edge confidence and `BrainSynapse` `q_composite`) as an intermediate associative graph step before falling back to `pgvector` / `sqlite-vec` cosine search, strictly bounded by tenant/project `SearchScope` RLS (`B-402`) and hop/latency caps.
