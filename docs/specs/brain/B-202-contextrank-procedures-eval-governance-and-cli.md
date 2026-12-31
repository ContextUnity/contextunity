---
id: B-202
title: ContextRank Projection, Procedure Promotion & Auto-Recall, Evaluation Governance, and Governance CLI
doc_type: contract
status: planned
services:
- brain
- router
- cli
- core
- sdk
release: '0.13'
depends_on:
- B-201
- W-201
- F-201
- R-301
- P-004
- P-205
guidance:
  hitl: pro
owners:
- packages/core/protos/brain.proto
- packages/core/src/contextunity/core/sdk/contextrank.py
- services/brain/src/contextunity/brain/contextrank/
- services/router/src/contextunity/router/conductor/
- services/router/src/contextunity/router/cortex/procedure_recall.py
- packages/cli/src/contextunity/cli/commands/governance.py
- packages/sdk/src/contextunity/sdk/clients/brain/
- services/brain/tests/test_contextrank.py
- services/router/tests/test_contextrank_consumer.py
- services/brain/tests/test_procedure_promotion.py
- services/router/tests/test_procedure_recall.py
- packages/cli/tests/test_governance_cli.py
invariants:
- 'INV-CONTEXTRANK-DERIVED-READONLY: ContextRank is computed exclusively as derived Brain metadata over governed signals and consumed read-only by RouterConductor/RetrieveContext/Forge/Registry; rank and optional epsilon-greedy exploration (exploration_rate=0.0 default) operate strictly within already policy- and budget-eligible candidates, record selection_mode (exploit | explore), and never grant token scopes, eligibility, or execution authority.'
- 'INV-PROCEDURE-NEUROPATH-AND-RECALL: Procedure BrainEngram promotion validates all NeuroPath owner receipts (generated, Shield classified, TestMan evaluated, Forge reviewed), rejects any Agentic Ethos or Effect Authorization weakening, and surfaces durable procedures + UDB anti-patterns automatically in RetrieveContext/CompilerAutoInject and RouterArchitect.'
- 'INV-EVAL-GOVERNANCE-REF-ONLY: Evaluation baseline and golden-dataset governance records approval/revocation transitions strictly over immutable WorkerTestMan owner refs without copying metrics or dataset bytes.'
---

# `ContextRank` Projection, Procedure Promotion & Auto-Recall, Evaluation Governance, and Governance CLI

## Outcome and Purpose

Close the self-learning cognitive loop in `0.13`:

1. Derived **`ContextRank`** projection in Brain + read-only consumption in `RouterConductor` (`selection.py`) and `RetrieveContext` ordering.
2. Governed **Procedure `BrainEngram` promotion (`NeuroPath` profile 1) + Pre-Run Procedure & Immune Recall**: validate complete `NeuroPath` receipts to promote repeated successful trajectories into `durable` `Procedure BrainEngrams`, and wire `RetrieveContext` / `CompilerAutoInject` + `RouterArchitect` (`R-301`) to automatically surface matching `durable` procedures and active `UDB` negative anti-patterns on subsequent runs.
3. **Evaluation baseline & golden-dataset governance** (human-calibrated LLM-judge oracle versioning) + **`contextunity governance` CLI**.

`NeuroPath` receipts use the Core vocabulary owned by
[P-004](../platform/P-004-neuropath-receipt-and-orchestration-vocabulary.md). Brain tables
this milestone adds (ContextRank metadata, procedure promotion, evaluation
governance refs) are registered in the `ContextSnapshot/v1` family registry by
[B-301](B-301-context-snapshot-backup-and-restore-proof.md), which follows this
milestone in `0.13`. [F-202](../forge/F-202-forge-supervised-lab-mode-adapters-and-cli.md)
Lab Mode consumes the durable procedures delivered here.

---

## Tasks in this milestone

### task: contextrank-projection-and-router-readonly-consumer

```yaml
task_ref: contextrank-projection-and-router-readonly-consumer
target: "Compute Brain-owned derived ContextRank over governed signals and wire read-only ordering in RouterConductor and RetrieveContext"
contract_revision: 3
depends_on:
  - B-201
  - P-205:sdk-package-extraction-and-wheel-proof
tags: [default]
scope:
  - packages/core/protos/brain.proto
  - packages/sdk/src/contextunity/sdk/clients/brain/
  - services/brain/src/contextunity/brain/contextrank/
  - services/router/src/contextunity/router/conductor/
  - services/brain/tests/test_contextrank.py
  - services/router/tests/test_contextrank_consumer.py
status: planned
invariants:
  - "INV-CONTEXTRANK-DERIVED-READONLY"
acceptance_criteria:
  - "GIVEN governed BrainCells, BrainSynapses, BrainEngrams, and _audit signals WHEN ContextRank computes THEN derived quality/trust/freshness scores persist as read-only metadata without requiring swarm signals."
  - "GIVEN RouterConductor and RetrieveContext selecting among already policy-eligible candidates WHEN ContextRank is enabled THEN rank adjusts ordering read-only, optional C0 exploration_rate (default 0.0) samples strictly within the policy- and budget-eligible pool while recording selection_mode ('exploit' | 'explore') in Execution Trace and BrainSynapse, and never admits policy-ineligible tools, models, or engrams."
subtasks:
  - subtask_ref: brain-contextrank-shadow-engine
    title: "Implement BrainCurator-owned derived ContextRank computation and read-only gRPC/SDK query"
  - subtask_ref: router-conductor-contextrank-wiring
    title: "Consume ContextRank read-only in RouterConductor/CheapestViable and RetrieveContext with default-off epsilon-greedy exploration, selection_mode provenance, and policy-precedence tests"
```

### task: procedure-promotion-immune-recall-and-eval-governance

```yaml
task_ref: procedure-promotion-immune-recall-and-eval-governance
target: "Close NeuroPath procedure BrainEngram promotion, wire automatic durable-procedure + UDB anti-pattern recall into Router, and ship TestMan baseline governance + CLI"
contract_revision: 3
depends_on:
  - contextrank-projection-and-router-readonly-consumer
  - W-201
  - F-201
  - R-301
  - P-004:neuropath-and-orchestration-contract-models
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/contextrank.py
  - services/brain/src/contextunity/brain/contextrank/
  - services/router/src/contextunity/router/cortex/procedure_recall.py
  - packages/cli/src/contextunity/cli/commands/governance.py
  - services/brain/tests/test_procedure_promotion.py
  - services/router/tests/test_procedure_recall.py
  - packages/cli/tests/test_governance_cli.py
status: planned
invariants:
  - "INV-PROCEDURE-NEUROPATH-AND-RECALL"
  - "INV-EVAL-GOVERNANCE-REF-ONLY"
acceptance_criteria:
  - "GIVEN a candidate procedure with complete NeuroPath receipts WHEN promoted THEN Brain validates every receipt, rejects any Agentic Ethos or Effect Authorization weakening, promotes the durable Procedure BrainEngram, and subsequent RetrieveContext / CompilerAutoInject / RouterArchitect calls under that scope_path automatically receive the durable procedure alongside active UDB anti-patterns."
  - "GIVEN immutable WorkerTestMan TestRunRecord and dataset refs WHEN approved or revoked via Governance CLI THEN transitions record over owner refs only, enforcing human-calibrated oracle checks for LLM-judge baselines."
subtasks:
  - subtask_ref: neuropath-procedure-promotion-and-router-recall
    title: "Implement Brain procedure promotion over NeuroPath receipts and wire durable procedure + UDB anti-pattern auto-recall in RetrieveContext/Router"
  - subtask_ref: evaluation-governance-and-cli
    title: "Add immutable TestRun baseline/golden approval transitions and contextunity governance CLI commands"
```
