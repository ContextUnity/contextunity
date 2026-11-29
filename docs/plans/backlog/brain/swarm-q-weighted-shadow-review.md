---
id: BKL-BRAIN-007
title: "Swarm Q-Weighted Multi-Agent Shadow Review (P9-X)"
doc_type: backlog
status: planned
services:
  - brain
  - worker
  - forge
kind: research
priority: low
problem: "Unclear whether offline multi-agent Q-weighted shadow adjudication over BrainEngrams, procedures, or Memory Linter findings delivers meaningful governance quality improvements over deterministic DualGating, Memory Linter, and human Forge review."
trigger: "Evaluate only after B-201/B-202 governance and F-201 Review Queues are running in production and real governance review bottlenecks justify multi-reviewer shadow experiments."
depends_on:
  - B-201
  - F-201
---

# Swarm Q-Weighted Multi-Agent Shadow Review (`P9-X`)

## Research Scope

- Offline shadow-only adjudication where Worker launches bounded reviewer agents against a governed target (`BrainEngram`, procedure, `Memory Linter` finding, or `Problem Thread`), records independent votes as `BrainSynapse` evidence, and weights votes by historical Q-values and source confidence caps.
- Strictly shadow by default (never auto-applies, never bypasses `BrainCurator`, never executes code, no P2P/network consensus). Neither `ContextRank` nor Router runtime orchestration depends on it.
