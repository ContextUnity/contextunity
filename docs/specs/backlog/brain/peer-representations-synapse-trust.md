---
id: BKL-BRAIN-009
title: "Peer Representations: Inter-Agent Trust and Competence Synapses"
doc_type: backlog
status: planned
services:
  - brain
  - router
  - core
kind: idea
priority: medium
problem: "In multi-agent swarms and federated A2A delegation, orchestrating agents lack structured memory of how reliably specific peer agents or subgraphs perform across task classes, forcing static delegation lists."
trigger: "After B-202 ContextRank and R-201/R-301 multi-agent swarms accumulate cross-agent execution traces, or alongside BKL-ROUTER-002 A2A federation."
depends_on:
  - B-202
  - R-301
owners:
  - services/brain/src/contextunity/brain/modules/synapses/
  - services/router/src/contextunity/router/cortex/
---

# Peer Representations: Inter-Agent Trust and Competence Synapses

## Summary

Model peer-agent reliability directly inside the existing `BrainSynapse` substrate rather than creating a separate reputation database:

- **Observer-to-Target Competence Records**: Specialized `BrainSynapse` records carrying `observer_id`, `target_id` (peer agent/role/graph identifier), task class, `fault_class` separation (`infra_fault` never penalizes peer competence), and derived `q_composite`.
- **Read-Only Swarm Delegation Signal**: Exposed through `ContextRank` read-only queries so `RouterArchitect` and A2A delegators prefer historically reliable peers within Shield-authorized capability boundaries while keeping policy eligibility strictly separate from trust scores.
