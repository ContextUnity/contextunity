---
id: R-301
title: RouterArchitect Goal-to-Task-DAG Planning, Immune Memory Recall, Replan Loop, and NeuroPath Checkpoint 1
doc_type: contract
status: planned
services:
- router
- core
- cli
release: '0.9'
depends_on:
- R-201
- B-101
- P-004
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/sdk/architect.py
- services/router/src/contextunity/router/cortex/architect/
- services/router/src/contextunity/router/cortex/router_censor.py
- packages/cli/src/contextunity/cli/commands/architect.py
- services/router/tests/architect/
- services/router/src/contextunity/router/service/architect_rpc.py
- packages/cli/tests/test_architect_cli.py
invariants:
- 'INV-ARCHITECT-CANDIDATE-ONLY: RouterArchitect emits closed, immutable TaskDagPlanCandidate and ArtifactCandidateRef artifacts only; preflight and compilation preview never register, execute, apply, approve, or promote candidates.'
- 'INV-ARCHITECT-IMMUNE-MEMORY-RECALL: Before generating or replanning a TaskDagPlanCandidate, RouterArchitect resolves bounded _doc blueprints (B-101), eligible BrainEngrams, and recurring UDB DebugCases / low-Q negative BrainSynapses in the authorized scope_path so plans reuse prior evidence and avoid known failure modes. Durable Procedure BrainEngram recall is added by B-202 and is not a precondition here.'
- 'INV-ARCHITECT-DEFAULT-OFF: RouterArchitect is default-off (C0 router.yml architect.enabled=false); when disabled, zero LLM/provider calls and zero proposal workspace writes occur.'
- 'INV-NEUROPATH-CHECKPOINT-1: Every candidate receives a content-addressed ArtifactCandidateRef and initial NeuroPath generated checkpoint without caller-supplied approval/safety booleans.'
- 'INV-TRINITY-VERIFIER-ROLE: Closed BrainSynapse/Execution Trace node_role vocabulary includes ''verifier'' alongside planner/worker/terminal/router so RouterCensor, ShieldSentry, and contract-check steps record distinct verification trajectories.'
---

# `RouterArchitect` Goal-to-Task-DAG Planning, Immune Memory Recall, Replan Loop, and `NeuroPath` Checkpoint 1

## Outcome and Purpose

Deliver `RouterArchitect` in `0.9` (`NeuroPath` Checkpoint 1) with closed **Immune Memory Recall** built in from the start: before proposing or replanning a `TaskDagPlanCandidate`, `RouterArchitect` queries `RetrieveContext` (`B-101` `_doc` blueprints + eligible `BrainEngrams`) alongside recurring `UDB` `DebugCase` faults and low-Q negative `BrainSynapses` in the target `scope_path`, runs `RouterConductor` and secured-compiler previews, and emits an immutable `ArtifactCandidateRef` for `S-202` `Constitution` and `W-202` `Sandman`/`TestMan`.

Recall in `0.9` covers the BrainEngrams that exist today (Phase 5 Engrams and
B-001 receipts), `_doc` blueprints, UDB cases, and low-Q synapses. Governed
durable `Procedure BrainEngram` promotion and its auto-recall arrive in
[B-202](../brain/B-202-contextrank-procedures-eval-governance-and-cli.md) (`0.13`), which
extends this recall path. `TaskDagPlanCandidate`, `ArtifactCandidateRef`, and
the `NeuroPath` checkpoint receipt are the Core types owned by
[P-004](../platform/P-004-neuropath-receipt-and-orchestration-vocabulary.md); this
milestone issues checkpoint 1 (`generated`).

---

## Tasks in this milestone

### task: routerarchitect-and-neuropath-contracts

```yaml
task_ref: routerarchitect-and-neuropath-contracts
target: "Define closed ArchitectRequest and ReplanRequest contracts, issue P-004 TaskDagPlanCandidate/ArtifactCandidateRef with the generated NeuroPath checkpoint, and wire the RouterCensor handoff"
contract_revision: 3
depends_on:
  - R-201
  - P-004:neuropath-and-orchestration-contract-models
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/architect.py
  - services/router/src/contextunity/router/cortex/architect/
  - services/router/src/contextunity/router/cortex/router_censor.py
  - services/router/tests/architect/
status: planned
invariants:
  - "INV-ARCHITECT-CANDIDATE-ONLY"
  - "INV-NEUROPATH-CHECKPOINT-1"
  - "INV-TRINITY-VERIFIER-ROLE"
acceptance_criteria:
  - "GIVEN malformed input, open Any bags, graph cycles, unknown capabilities, missing verifiers, or budget overflow WHEN ArchitectRequest or TaskDagPlanCandidate is validated THEN the contract fails closed."
  - "GIVEN RouterCensor emits terminal request_replan or verification steps execute WHEN recorded in BrainSynapse and Execution Trace THEN verification steps carry node_role='verifier' and a bounded ReplanRequest referencing immutable prior plan/verdict/UDB evidence refs is produced without mutating live topology."
subtasks:
  - subtask_ref: closed-architect-and-neuropath-models
    title: "Add frozen ArchitectRequest/ReplanRequest models, issue P-004 candidate types with the generated checkpoint, and add the 'verifier' node_role"
  - subtask_ref: censor-replan-handoff
    title: "Emit typed ReplanRequest and node_role='verifier' trace/synapse markers from RouterCensor verdicts"
```

### task: routerarchitect-immune-recall-and-lab-plan-cli

```yaml
task_ref: routerarchitect-immune-recall-and-lab-plan-cli
target: "Implement default-off RouterArchitect service with pre-planning Engram + UDB/low-Q immune memory recall, compiler preview, confined proposal writer, and lab plan CLI"
contract_revision: 2
depends_on:
  - routerarchitect-and-neuropath-contracts
  - B-101
tags: [default]
scope:
  - services/router/src/contextunity/router/cortex/architect/
  - services/router/src/contextunity/router/service/architect_rpc.py
  - packages/cli/src/contextunity/cli/commands/architect.py
  - services/router/tests/architect/test_immune_recall.py
  - packages/cli/tests/test_architect_cli.py
status: planned
invariants:
  - "INV-ARCHITECT-CANDIDATE-ONLY"
  - "INV-ARCHITECT-IMMUNE-MEMORY-RECALL"
  - "INV-ARCHITECT-DEFAULT-OFF"
  - "INV-NEUROPATH-CHECKPOINT-1"
acceptance_criteria:
  - "GIVEN C0 router.yml architect.enabled=false WHEN lab plan is invoked THEN zero model/provider calls and zero proposal workspace writes occur."
  - "GIVEN C0 router.yml architect.enabled=true and a goal under a scope_path containing eligible BrainEngrams and recurring UDB DebugCases/low-Q BrainSynapses WHEN lab plan runs THEN Architect injects bounded procedure and anti-pattern evidence into planning context, validates preflight/Conductor/compiler previews, and writes only a confined ArtifactCandidateRef."
subtasks:
  - subtask_ref: architect-immune-recall-and-preview-service
    title: "Wire pre-planning RetrieveContext + UDB/low-Q Synapse recall into RouterArchitect -> preflight -> RouterConductor -> compiler preview"
  - subtask_ref: lab-plan-cli-caller
    title: "Expose bounded CLI lab plan surface with gate-off, immune-recall provenance, and path-escape fail-closed tests"
```
