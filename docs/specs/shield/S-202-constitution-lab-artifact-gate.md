---
id: S-202
title: Shield Constitution Classification Gate for Autonomous Candidates
doc_type: contract
status: planned
services:
- shield
- core
- sdk
release: '0.10'
depends_on:
- S-101
- P-004
- P-205
guidance:
  hitl: pro
owners:
- packages/core/protos/shield.proto
- packages/core/src/contextunity/core/sdk/constitution.py
- services/shield/src/contextunity/shield/constitution/
- services/shield/src/contextunity/shield/service/handlers/constitution.py
- services/shield/tests/test_constitution_classifier.py
- packages/sdk/src/contextunity/sdk/clients/shield.py
- services/shield/tests/test_constitution_rpc.py
invariants:
- 'INV-CONSTITUTION-DETERMINISTIC-GATE: Autonomous candidates (RouterArchitect DAG plans, Lab patches, executable scripts/manifests) must pass deterministic rule/AST classification and receive a signed Shield verdict before WorkerSandman (W-102) or WorkerTestMan (W-201) execution.'
- 'INV-CONSTITUTION-HUMAN-LOCK: Policy-modifying, privilege-escalating, or high-risk autonomous candidates require explicit human approval and can never self-approve.'
- 'INV-HARMLESS-INVARIANT-FLOOR: Core/Shield defines a non-configurable HarmlessInvariant baseline (forbidding secret/key exfiltration, auth/RLS/HITL bypass, and Constitution/Shield self-modification) that tenant/project profiles can only tighten, never weaken or disable; unsupported AST constructs or ambiguous risk fail closed via Escalation Protocol to require_human_review or deny with a typed uncertainty_reason.'
---

# Shield Constitution Classification Gate for Autonomous Candidates

## Outcome and Purpose

Establish the Shield `Constitution` (`ShieldSentry`) gate (`NeuroPath` Checkpoint 2) in **`0.10`** directly ahead of `WorkerSandman` (`W-102`) so untrusted code execution (`ExecuteCode`) and autonomous candidate pipelines (`W-202`) require a deterministic, signed Shield classification verdict from day one.

The signed verdict is the `shield_classified` checkpoint of the P-004
`NeuroPathReceipt` ([P-004](../platform/P-004-neuropath-receipt-and-orchestration-vocabulary.md)).
A `require_human_review` verdict is terminal for the classifying call: the
candidate becomes a Brain review item in [F-201](../forge/F-201-forge-worker-testman-views-and-review-queues.md)
and an approval starts a new run. No workflow parks waiting for input, so
durable wait-for-input (`BKL-WORKER-002`) is not needed here.

---

## Tasks in this milestone

### task: constitution-rule-and-ast-classifier

```yaml
task_ref: constitution-rule-and-ast-classifier
target: "Implement deterministic Constitution policy/AST classifier for autonomous candidate artifacts returning closed risk tiers and required approval modes"
contract_revision: 3
depends_on:
  - S-101:effect-authorization-contracts-and-engine
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/constitution.py
  - services/shield/src/contextunity/shield/constitution/
  - services/shield/tests/test_constitution_classifier.py
status: planned
invariants:
  - "INV-CONSTITUTION-DETERMINISTIC-GATE"
  - "INV-CONSTITUTION-HUMAN-LOCK"
  - "INV-HARMLESS-INVARIANT-FLOOR"
acceptance_criteria:
  - "GIVEN a candidate DAG plan, patch, execution manifest, or script WHEN classified by Shield Constitution gate THEN deterministic rules emit a closed verdict (allow_sandbox | require_human_review | deny) bound to candidate/profile versions with cited rule IDs and an atomic SecurityAuditRecord."
  - "GIVEN a candidate modifying security policy, auth boundaries, or forbidden paths, OR a tenant/project profile attempting to disable a HarmlessInvariant floor rule, OR an unsupported/obfuscated AST construct WHEN classified THEN HarmlessInvariant enforces fail-closed Escalation Protocol to require_human_review or deny with a typed uncertainty_reason and zero auto-execution bypass."
subtasks:
  - subtask_ref: constitution-policy-models
    title: "Define closed candidate classification request/verdict contracts, non-configurable HarmlessInvariant floor, Escalation Protocol uncertainty_reason, and deterministic rule/AST evaluator"
  - subtask_ref: constitution-classifier-tests
    title: "Add unit tests covering safe sandbox candidates, HarmlessInvariant anti-weakening, unknown-AST escalation, policy-touching human locks, and denied artifacts"
```

### task: constitution-gate-rpc-and-sdk

```yaml
task_ref: constitution-gate-rpc-and-sdk
target: "Expose signed candidate classification RPC in ShieldService and Core SDK client for WorkerSandman, RouterArchitect, and Forge consumers"
contract_revision: 3
depends_on:
  - constitution-rule-and-ast-classifier
  - S-101:adr0015-envelope-dek-and-protection-receipts
  - P-004:neuropath-and-orchestration-contract-models
  - P-205:sdk-package-extraction-and-wheel-proof
tags: [default]
scope:
  - packages/core/protos/shield.proto
  - packages/sdk/src/contextunity/sdk/clients/shield.py
  - services/shield/src/contextunity/shield/service/handlers/constitution.py
  - services/shield/tests/test_constitution_rpc.py
status: planned
invariants:
  - "INV-CONSTITUTION-DETERMINISTIC-GATE"
acceptance_criteria:
  - "GIVEN an authorized service caller submitting a candidate digest WHEN calling Shield ClassifyCandidate RPC THEN Shield returns a signed verdict bound to candidate digest, profile version, tenant/project, and expiry."
subtasks:
  - subtask_ref: constitution-rpc-and-client
    title: "Wire ClassifyCandidate RPC, Shield handler, and Core SDK client wrapper"
  - subtask_ref: constitution-rpc-inproc-tests
    title: "Add in-process gRPC tests verifying signed verdicts, digest binding, and unauthorized-caller denial"
```
