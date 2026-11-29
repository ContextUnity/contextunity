---
id: BKL-ROUTER-002
title: "A2A 1.0 Federation and Governed Peer Delegation"
doc_type: backlog
status: planned
services:
  - router
  - shield
  - core
kind: idea
priority: low
problem: "ContextUnity cannot yet advertise approved graphs via A2A Agent Cards or delegate bounded work to external A2A-compliant agents; services/router/.../modules/protocols/a2a.py is a 23-line stub."
trigger: "First concrete external agent-to-agent federation requirement after R-201 and S-101 land."
depends_on:
  - R-201
  - S-101
---

# A2A 1.0 Federation and Governed Peer Delegation

## Idea Summary

Allow ContextUnity instances and external agents to discover capabilities and delegate bounded work without exposing internal graph topology, memory, tools, or tenant authority:
- **Inbound A2A 1.0 adapter**: public/extended Agent Card projection mapping `skill_id` to compiled registered graphs; external principal maps to an attenuated `ContextToken` authorized by Shield (Agent Card never authorizes execution).
- **Outbound `peer:*` client**: bounded synchronous delegation with closed offer/commitment contracts, recipient-bound artifact exports (never raw internal PassByRef refs), and Execution Trace / Shield Audit evidence.
- **Durable delegation**: deferred until `BKL-WORKER-002` (Durable GoalWorkflow) defines resumable cross-run delegation callbacks.
