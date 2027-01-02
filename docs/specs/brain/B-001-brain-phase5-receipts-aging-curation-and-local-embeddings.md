---
id: B-001
title: 'Brain Phase-5 Closure: Engram CellEdge Receipts, Synapse Q-Aging, External Edge Curation, and Local Embeddings'
doc_type: contract
status: planned
services:
- brain
- cli
release: '0.6'
depends_on:
- P-001
- P-102
guidance:
  hitl: pro
owners:
- services/brain/src/contextunity/brain/engrams/
- services/brain/src/contextunity/brain/service/handlers/engrams.py
- services/brain/src/contextunity/brain/storage/
- services/brain/src/contextunity/brain/synapse_aging.py
- services/brain/src/contextunity/brain/embedding_space.py
- packages/cli/src/contextunity/cli/commands/engrams.py
- packages/cli/src/contextunity/cli/local/runtime_env.py
- services/brain/tests/test_engram_celledge_receipts.py
- services/brain/src/contextunity/brain/service/handlers/synapses.py
- services/brain/src/contextunity/brain/core/config/main.py
- services/brain/tests/test_synapse_aging.py
- services/brain/src/contextunity/brain/cell_edges.py
- services/brain/tests/test_celledge_curation_and_embeddings.py
- packages/cli/tests/test_celledge_curation_cli.py
invariants:
- 'INV-ENGRAM-EDGE-RECEIPT: Every StructuredCellEdgeRow materialized in Engram View is backed by an immutable subject-bound EngramCellEdgeSubjectReceipt validated across handler, Curator, storage protocol, and SQLite/PostgreSQL adapters.'
- 'INV-SYNAPSE-Q-AGING-CANONICAL: Synapse Q-value aging updates only q_action, q_hypothesis, and q_relevance via the canonical Synapse API with q_composite strictly derived, excluding infra/upstream/policy/reference faults and _test/_doc by default.'
- 'INV-LOCAL-EMBEDDING-TRUTHFUL: contextunity local up (packages/cli/src/contextunity/cli/main.py local_up_command, environment from local/runtime_env.py) keeps Brain embedding enrichment off unless the operator sets it explicitly; when explicitly enabled, GetEmbeddingCapability reports missing optional sqlite-vec or provider packages truthfully and retrieval degrades cleanly to exact/lexical.'
- 'INV-CELLEDGE-CURATION-FAILCLOSED: External CellEdge curation via the CLI validates canonical endpoints, tenant scope, and token permissions through Brain handlers without bypassing revision immutability.'
---

# Brain Phase-5 Closure: Engram CellEdge Receipts, Synapse Q-Aging, External Edge Curation, and Local Embeddings

## Outcome and Purpose

Close the remaining Phase 5 Brain tails in `0.6` with zero cross-service blockers:
1. Reconcile and verify the A1–A3 acceptance matrix for `EngramCellEdgeSubjectReceipt` (`CU-380` follow-on) across SQLite and PostgreSQL.
2. Ship default-off `Synapse Q-value aging` (`CU-388`) through the canonical Synapse API (`brain.yml: synapses.aging_enabled`). Brain owns the aging policy and the idempotent aging cycle; the scheduled Worker `synapse_aging` workflow is registered by [W-001](../worker/W-001-worker-actors-registry-and-dual-runtime-parity.md) in its closed workflow registry.
3. Ship external `CellEdge` curation CLI commands over canonical `CreateCellEdges`/`ReviseCellEdges` handlers. Command-registry and MCP writer work is deferred (P-103).
4. Keep local Brain embedding enrichment an explicit opt-in in `contextunity local up`, with truthful capability reporting and lexical fallback when `sqlite-vec` or provider packages are absent. Local runs have no scheduled embedding-job consumer, so default-on activation moves to B-002 (pending caps and readiness guards) with W-001 (Worker schedule) and P-104 (local Brain service).

---

## Tasks in this milestone

### task: engram-celledge-subject-receipt-closure

```yaml
task_ref: engram-celledge-subject-receipt-closure
target: "Complete and verify A1-A3 subject-bound EngramCellEdgeSubjectReceipt acceptance across SQLite and PostgreSQL"
contract_revision: 2
depends_on: []
tags: [default]
scope:
  - services/brain/src/contextunity/brain/engrams/
  - services/brain/src/contextunity/brain/service/handlers/engrams.py
  - services/brain/src/contextunity/brain/storage/
  - services/brain/tests/test_engram_celledge_receipts.py
status: planned
invariants:
  - "INV-ENGRAM-EDGE-RECEIPT"
acceptance_criteria:
  - "GIVEN Engram curation/proposal and GetEngramView requests WHEN served on SQLite and PostgreSQL THEN EngramVerifiedSubject equality is asserted across every transition and StructuredCellEdgeRow constructs exclusively via validated persisted receipts."
subtasks:
  - subtask_ref: verified-subject-transition-proof
    title: "Enforce EngramVerifiedSubject equality across handler, Curator, protocol, and SQLite/PG adapters"
  - subtask_ref: celledge-receipt-parity-tests
    title: "Add SQLite and PostgreSQL acceptance tests for A1-A3 subject-pinning and mismatch denial"
```

### task: synapse-q-value-aging

```yaml
task_ref: synapse-q-value-aging
target: "Implement default-off BrainSynapse Q-value aging policy and the Brain-owned idempotent aging cycle (CU-388); Worker scheduling is registered by W-001"
contract_revision: 2
depends_on: []
tags: [default]
scope:
  - services/brain/src/contextunity/brain/synapse_aging.py
  - services/brain/src/contextunity/brain/service/handlers/synapses.py
  - services/brain/src/contextunity/brain/core/config/main.py
  - services/brain/tests/test_synapse_aging.py
status: planned
invariants:
  - "INV-SYNAPSE-Q-AGING-CANONICAL"
acceptance_criteria:
  - "GIVEN brain.yml synapses.aging_enabled=true WHEN an aging cycle runs THEN stale eligible Q dimensions decay idempotently via canonical Synapse API, q_composite recomputes automatically, infra/upstream/policy/reference faults and _test/_doc are excluded, and SynapseAgingDecision records every outcome."
  - "GIVEN synapses.aging_enabled=false WHEN checked THEN zero candidates dispatch and zero Q mutations occur."
subtasks:
  - subtask_ref: synapse-aging-policy-and-decision
    title: "Add Brain-owned aging config, idempotency window, canonical update handler, and SynapseAgingDecision record"
  - subtask_ref: synapse-aging-tests
    title: "Add gate-off, idempotency, fault-exclusion, and composite-readonly tests"
```

### task: external-celledge-curation-and-local-embeddings

```yaml
task_ref: external-celledge-curation-and-local-embeddings
target: "Expose bounded CLI CellEdge curation commands and keep local Brain embeddings an explicit opt-in with truthful degradation"
contract_revision: 3
depends_on: []
tags: [default]
scope:
  - packages/cli/src/contextunity/cli/commands/engrams.py
  - packages/cli/src/contextunity/cli/local/runtime_env.py
  - services/brain/src/contextunity/brain/cell_edges.py
  - services/brain/src/contextunity/brain/embedding_space.py
  - services/brain/tests/test_celledge_curation_and_embeddings.py
  - packages/cli/tests/test_celledge_curation_cli.py
status: planned
invariants:
  - "INV-LOCAL-EMBEDDING-TRUTHFUL"
  - "INV-CELLEDGE-CURATION-FAILCLOSED"
acceptance_criteria:
  - "GIVEN an operator curating CellEdges via CLI WHEN valid or invalid edge payloads are submitted THEN canonical Brain handlers enforce revision immutability, tenant scope, and token authorization."
  - "GIVEN contextunity local up starting local Brain WHEN the operator has not set the embedding gate THEN embeddings stay disabled and retrieval is exact/lexical; WHEN the gate is explicitly enabled and sqlite-vec or embedding providers are absent THEN GetEmbeddingCapability reports the missing runtime truthfully and retrieval degrades cleanly to exact/lexical."
subtasks:
  - subtask_ref: cli-celledge-curation-commands
    title: "Wire bounded CLI CellEdge create/revise/inspect commands over canonical Brain SDK"
  - subtask_ref: local-up-default-embedding-posture
    title: "Prove local up leaves Brain embedding enrichment off by default, honours an explicit opt-in, and degrades truthfully"
```
