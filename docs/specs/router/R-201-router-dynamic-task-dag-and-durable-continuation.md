---
id: R-201
title: Router-Owned Inline Dynamic Task DAG, Parallel Batch Node, Blackboard Sticker Admission, and Worker Durable DAG Orchestration
doc_type: contract
status: planned
services:
- router
- worker
- brain
- core
- sdk
release: '0.9'
depends_on:
- W-001
- P-004
- P-205
- R-104
- B-002
guidance:
  hitl: pro
owners:
- services/router/src/contextunity/router/cortex/
- services/worker/src/contextunity/worker/jobs/router_dag.py
- services/brain/src/contextunity/brain/service/handlers/blackboard.py
- packages/core/src/contextunity/core/manifest/
- packages/core/src/contextunity/core/sdk/dag.py
- services/router/pyproject.toml
- packages/sdk/src/contextunity/sdk/bootstrap/
- services/router/tests/dag/test_langgraph_pin_regressions.py
- packages/core/tests/manifest/
- services/router/src/contextunity/router/modules/tools/subagent_tools.py
- services/router/tests/dag/
- packages/core/protos/brain.proto
- packages/sdk/src/contextunity/sdk/clients/brain/
- services/brain/src/contextunity/brain/service/handlers/
- services/brain/src/contextunity/brain/storage/
- services/brain/tests/test_blackboard_stickers.py
- packages/core/protos/worker.proto
- services/router/src/contextunity/router/service/dag_runner.py
- services/worker/tests/test_router_dag_workflow.py
invariants:
- 'INV-ROUTER-STATELESS-SEMANTIC-AUTHORITY: Router owns manifest orchestration roles, TaskDagPlan validation, inline LangGraph 1.2 Send/Command scheduling, declarative type: parallel (N x M) batch fan-out, and FinalVerdict emission while remaining strictly stateless between completed GraphRuns.'
- 'INV-ADR0016-WORKER-DURABLE-DAG: Durable multi-step or batch TaskDagPlan execution runs inside Worker RouterGraphDagWorkflow over CAS-versioned WorkflowRunRecord (PATH L Huey + PATH T Temporal); Worker tracks mechanical task completion/result_refs, propagates explicit ADR-0008 recovered provenance into resumed step Execution Traces, and invokes stateless Router bounded GraphRuns (including replan graphs on request_replan) with zero parked Router graphs, zero Router workflow tables, and zero reverse Worker-to-Router callback channels.'
- 'INV-BLACKBOARD-STICKER-ADMISSION: Menu-visible Blackboard writes persist closed BlackboardSticker/v1 metadata (sticker_kind, content_hash); ListBlackboardMetadata returns metadata without payload bytes; Router owns node admission over declared sticker_kind conditions without Brain acting as a broker or agents self-admitting.'
- 'INV-NO-SYNTHETIC-SUBAGENTS: Legacy SubAgentOrchestrator, SubAgentSpawner, unenforced SubAgentConfig capability fields, and workflow_type=''subagent'' are removed.'
---

# Router-Owned Inline Dynamic Task DAG, Parallel Batch Node, Blackboard Sticker Admission, and Worker Durable DAG Orchestration

## Outcome and Purpose

Deliver the `0.9` dynamic and parallel execution architecture strictly aligned with `ADR-0004` and `ADR-0016`:

1. **LangGraph 1.2 pin, Manifest orchestration roles, Inline `TaskDagPlan`, & `type: parallel` (`C0–C2`, `C6`)**:
   - Pin and regression-verify LangGraph 1.2 (the live lock resolves 1.1.6) (`Send`, reducers, `Command(update, goto)`, isolated subgraphs without relying on unverified parallel `error_handler` behavior).
   - Add closed manifest `orchestration.roles` and allowlisted `worker.config.execution_profiles` (`ArtifactGenerator` + SDK bootstrap) as an additive extension of the live `v1alpha10` schema ([ADR-0021](../../adr/0021-manifest-v1alpha10-standalone-tools-and-direct-execution.md)).
   - `TaskDagPlan` uses the Core vocabulary owned by [P-004](../platform/P-004-neuropath-receipt-and-orchestration-vocabulary.md); this milestone implements its validation and execution.
   - Generalize `cortex/task_dag.py` to validated inline `TaskDagPlan`/`TaskSpec` execution + declarative `type: parallel` (`N inputs × M models`) batch node, and delete legacy `SubAgentOrchestrator`/`SubAgentSpawner`/`SubAgentConfig`/`workflow_type="subagent"`.
2. **`BlackboardSticker/v1` active-cell menu & Router node admission (`DG-S1..S3`)**: `WriteBlackboard` sticker projection, metadata-only `ListBlackboardMetadata` RPC/SDK/tool, and compiled node `sticker_kind` admission.
3. **Pure `ADR-0016` Worker Durable DAG (`RouterGraphDagWorkflow`)**: Worker (`W-001` `PATH L` + `PATH T`) owns durable `TaskDagPlan` progression in `WorkflowRunRecord` and invokes stateless Router (`StreamAgent` / `ExecuteAgent`) as a fresh bounded `GraphRun` for each ready step (and invokes the registered planner graph when `FinalVerdict` requests replan), using closed non-secret delegation intents so Worker never mints or caches bearer tokens.

Sibling boundary: the ContextUnity ACDD repository has its own blackboard
(`acdd_blackboard`) for agent coordination. It is a separate tool-side store;
this milestone's `BlackboardSticker/v1` lives only in Brain and shares no code
or data with it.

---

## Tasks in this milestone

### task: langgraph-pin-and-manifest-orchestration-roles

```yaml
task_ref: langgraph-pin-and-manifest-orchestration-roles
target: "Pin LangGraph 1.2 with compatibility regressions and add closed manifest orchestration.roles and allowlisted Worker execution_profiles to the v1alpha10 schema and SDK bootstrap"
contract_revision: 3
depends_on:
  - P-205:sdk-package-extraction-and-wheel-proof
tags: [default]
scope:
  - services/router/pyproject.toml
  - packages/core/src/contextunity/core/manifest/
  - packages/sdk/src/contextunity/sdk/bootstrap/
  - services/router/tests/dag/test_langgraph_pin_regressions.py
  - packages/core/tests/manifest/
status: planned
invariants:
  - "INV-ROUTER-STATELESS-SEMANTIC-AUTHORITY"
acceptance_criteria:
  - "GIVEN LangGraph 1.2 pinned WHEN the Send, reducer, Command(update, goto), and isolated-subgraph regression suite runs THEN it passes without relying on parallel error_handler behavior."
  - "GIVEN manifest orchestration.roles referencing registered child graphs and allowlisted Worker profiles WHEN validated and bootstrapped THEN unknown roles, raw workflow names, cycles, and undeclared toolkits reject fail-closed, and existing v1alpha10 manifests without the section still validate."
subtasks:
  - subtask_ref: langgraph-1-2-pin
    title: "Pin LangGraph 1.2 and add compatibility regressions"
  - subtask_ref: manifest-orchestration-roles
    title: "Add additive v1alpha10 orchestration.roles + Worker execution_profiles schema and SDK bootstrap"
```

### task: inline-task-dag-and-parallel-node

```yaml
task_ref: inline-task-dag-and-parallel-node
target: "Generalize inline TaskDagPlan Send/Command execution with a declarative type: parallel (N x M) node and delete legacy subagent stubs"
contract_revision: 3
depends_on:
  - langgraph-pin-and-manifest-orchestration-roles
  - P-004:neuropath-and-orchestration-contract-models
  - R-104:router-dead-code-layering-and-perf
tags: [default]
scope:
  - services/router/src/contextunity/router/cortex/task_dag.py
  - services/router/src/contextunity/router/cortex/task_dag_runtime.py
  - services/router/src/contextunity/router/cortex/compiler/
  - services/router/src/contextunity/router/cortex/subagents/
  - services/router/src/contextunity/router/modules/tools/subagent_tools.py
  - services/router/tests/dag/
status: planned
invariants:
  - "INV-ROUTER-STATELESS-SEMANTIC-AUTHORITY"
  - "INV-NO-SYNTHETIC-SUBAGENTS"
acceptance_criteria:
  - "GIVEN a validated inline TaskDagPlan or declarative type: parallel (N x M) manifest node WHEN executed in one bounded GraphRun THEN ready tasks fan out via Send, merge deterministically via CoordinationFrame/PassByRef, and emit a FinalVerdict."
  - "GIVEN the codebase after cleanup WHEN searched for SubAgentOrchestrator, SubAgentSpawner, or workflow_type='subagent' THEN zero synthetic subagent stubs remain."
subtasks:
  - subtask_ref: generic-inline-task-dag-and-parallel-batch-node
    title: "Implement generic inline TaskDagPlan Send/Command scheduler and make_secure_node type: parallel (N x M) executor"
  - subtask_ref: retire-legacy-subagent-stubs
    title: "Delete SubAgentOrchestrator, SubAgentSpawner, unenforced SubAgentConfig fields, and workflow_type='subagent'"
```

### task: blackboard-sticker-menu-and-router-admission

```yaml
task_ref: blackboard-sticker-menu-and-router-admission
target: "Ship BlackboardSticker/v1 write projection, metadata-only ListBlackboardMetadata RPC/SDK/tool, and Router compiler node admission over declared sticker_kind (DG-S1..S3)"
contract_revision: 3
depends_on:
  - inline-task-dag-and-parallel-node
  - B-002:brain-handler-authorization-closure
tags: [default]
scope:
  - packages/core/protos/brain.proto
  - packages/sdk/src/contextunity/sdk/clients/brain/
  - services/brain/src/contextunity/brain/service/handlers/
  - services/brain/src/contextunity/brain/storage/
  - services/router/src/contextunity/router/cortex/compiler/
  - services/brain/tests/test_blackboard_stickers.py
  - services/router/tests/dag/test_blackboard_admission.py
status: planned
invariants:
  - "INV-BLACKBOARD-STICKER-ADMISSION"
acceptance_criteria:
  - "GIVEN a menu-visible Blackboard write with valid sticker_kind and content_hash WHEN ListBlackboardMetadata queries a non-empty scope_path THEN metadata rows return without payload bytes and ReadBlackboard(ids) retrieves payloads explicitly."
  - "GIVEN a compiled graph node with a declared sticker_kind admission condition WHEN a matching sticker exists under bound scope_path THEN Router admits the node while rejecting agent self-admission, cross-tenant scope, or missing sticker fields fail-closed."
subtasks:
  - subtask_ref: brain-blackboard-sticker-and-list-metadata
    title: "Extend WriteBlackboard for BlackboardSticker/v1 and add ListBlackboardMetadata proto/handler/SQLite/PG/SDK"
  - subtask_ref: router-sticker-admission-compiler
    title: "Add Router platform tool projection and compiler/runtime sticker_kind node admission without altering CoordinationFrame"
```

### task: worker-durable-router-graph-dag-workflow

```yaml
task_ref: worker-durable-router-graph-dag-workflow
target: "Implement ADR-0016 Worker RouterGraphDagWorkflow over W-001 WorkflowRunRecord invoking stateless bounded Router GraphRuns per ready task on PATH L and PATH T"
contract_revision: 3
depends_on:
  - inline-task-dag-and-parallel-node
  - W-001
tags: [default]
scope:
  - packages/core/protos/worker.proto
  - packages/core/src/contextunity/core/sdk/dag.py
  - services/worker/src/contextunity/worker/jobs/router_dag.py
  - services/router/src/contextunity/router/service/dag_runner.py
  - services/worker/tests/test_router_dag_workflow.py
  - services/router/tests/dag/test_durable_dag_continuation.py
status: planned
invariants:
  - "INV-ROUTER-STATELESS-SEMANTIC-AUTHORITY"
  - "INV-ADR0016-WORKER-DURABLE-DAG"
acceptance_criteria:
  - "GIVEN a durable RouterGraphTaskRequest carrying an immutable TaskDagPlan/registered graph ref and closed non-secret delegation intent WHEN executed by Worker RouterGraphDagWorkflow on PATH L or PATH T THEN Worker persists mechanical step progress in WorkflowRunRecord, invokes stateless Router StreamAgent/ExecuteAgent per ready task (and planner graph on request_replan), survives Worker restart without duplicate completed GraphRuns while tagging resumed traces with ADR-0008 recovered provenance, and stores zero workflow state in Router."
  - "GIVEN an unregistered graph ref, mismatched tenant/project delegation intent, or cancelled workflow WHEN executed THEN Worker and Router fence new starts and fail closed without bearer-token caching."
subtasks:
  - subtask_ref: router-graph-dag-workflow-engine-neutral
    title: "Implement engine-neutral RouterGraphDagWorkflow on W-001 registry driving ready tasks and request_replan steps via Router StreamAgent"
  - subtask_ref: delegation-intent-and-replay-parity-tests
    title: "Enforce closed non-secret delegation intent verification and prove PATH L/PATH T restart/replay idempotency without duplicate GraphRuns"
```
