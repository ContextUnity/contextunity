---
id: BKL-ROUTER-005
title: "Development Graph Extensions: Synapse Q Route Bias, UDB Triage, Federated Review, and Fixed ACDD Graph"
doc_type: backlog
status: planned
services:
  - router
  - brain
  - forge
  - core
kind: idea
priority: low
problem: "Beyond R-201 BlackboardSticker admission (DG-S1..S3), R-203 ACP projection + classic-coding (Bootstrap A/C), and R-301/B-202 pre-run Procedure/UDB immune recall, optional development-graph slices (DG-S4/S5/S7, Bootstrap B external review adapter, and Bootstrap D opt-in acdd-development fixed graph) remain deferred until core governance and ProblemThread triage mature."
trigger: "Evaluate after R-201, R-203, R-301, B-201, B-202, and F-202 Lab Mode run against real coding/triage workloads."
depends_on:
  - R-201
  - R-203
  - R-301
  - B-201
  - B-202
owners:
  - services/router/src/contextunity/router/cortex/
  - services/forge/src/contextunity/forge/
---

# Development Graph Extensions (`DG-S4`, `DG-S5`, `DG-S7`, `Bootstrap B`)

## Remaining slices from `Forge Development Graph`

1. **`DG-S4` — Explicit `TraverseCellGraph` vs auto-inject guidance**: Codify manifest/tool boundary rules distinguishing bounded `CompilerAutoInject` pre-node context (including `B-202` durable `Procedure BrainEngram` & `UDB` recall) from agent-driven multi-hop `traverse_cell_graph` exploration (never creating sticker-to-sticker edges).
2. **`DG-S5` — `BrainSynapse` Q-value route bias baseline**: Consume governed `q_composite` scores inside `RouterConductor` as an optional tie-breaker across already policy-eligible graph routes without creating a separate routing database.
3. **`DG-S7` — Typed UDB / `ProblemThread` triage graph**: Compiled diagnostic graph consuming typed UDB `DebugCase` and `B-201` `ProblemThread` refs (with optional hot `BlackboardSticker` pointing to `owner_ref`) without turning Blackboard into a pub/sub event bus.
4. **`Bootstrap B` — Federated external code-review binding**: Invoke bounded external review agents (e.g., `pi-review-agents`) as project `federated:*` nodes pinned to verified worktree/revision digests under narrow tool envelopes.
5. **`Bootstrap D` — Opt-in fixed `acdd-development` `GraphManifest`**: Register an independent, opt-in `acdd-development` graph template in the generic project graph registry reusing `R-203` `work.plan` projection and `Bootstrap B` external review, enforcing explicit evidence, validation, and fail-closed terminal checks without compiling repository ACDD scripts or schemas.
