---
id: R-201
title: "Router-Owned Inline Dynamic Task DAG, Parallel Batch Node, Blackboard Sticker Admission, and Worker Durable DAG Orchestration"
doc_type: contract
status: planned
services:
  - router
  - worker
  - brain
  - core
release: "0.9"
owners:
  - services/router/src/contextunity/router/cortex/
  - services/worker/src/contextunity/worker/jobs/router_dag.py
  - services/brain/src/contextunity/brain/service/handlers/blackboard.py
  - packages/core/src/contextunity/core/manifest/
  - packages/core/src/contextunity/core/sdk/dag.py
depends_on:
  - W-001
invariants:
  - "INV-ROUTER-STATELESS-SEMANTIC-AUTHORITY: Router owns manifest orchestration roles, TaskDagPlan validation, inline LangGraph 1.2 Send/Command scheduling, declarative type: parallel (N x M) batch fan-out, and FinalVerdict emission while remaining strictly stateless between completed GraphRuns."
  - "INV-ADR0016-WORKER-DURABLE-DAG: Durable multi-step or batch TaskDagPlan execution runs inside Worker RouterGraphDagWorkflow over CAS-versioned WorkflowRunRecord (PATH L Huey + PATH T Temporal); Worker tracks mechanical task completion/result_refs, propagates explicit ADR-0008 recovered provenance into resumed step Execution Traces, and invokes stateless Router bounded GraphRuns (including replan graphs on request_replan) with zero parked Router graphs, zero Router workflow tables, and zero reverse Worker-to-Router callback channels."
  - "INV-BLACKBOARD-STICKER-ADMISSION: Menu-visible Blackboard writes persist closed BlackboardSticker/v1 metadata (sticker_kind, content_hash); ListBlackboardMetadata returns metadata without payload bytes; Router owns node admission over declared sticker_kind conditions without Brain acting as a broker or agents self-admitting."
  - "INV-NO-SYNTHETIC-SUBAGENTS: Legacy SubAgentOrchestrator, SubAgentSpawner, unenforced SubAgentConfig capability fields, and workflow_type='subagent' are removed."
---

# Router-Owned Inline Dynamic Task DAG, Parallel Batch Node, Blackboard Sticker Admission, and Worker Durable DAG Orchestration

## Outcome and Purpose

Deliver the `0.9` dynamic and parallel execution architecture strictly aligned with `ADR-0004` and `ADR-0016`:

1. **LangGraph 1.2 pin, Manifest orchestration roles, Inline `TaskDagPlan`, & `type: parallel` (`C0–C2`, `C6`)**:
   - Pin and regression-verify LangGraph 1.2 (`Send`, reducers, `Command(update, goto)`, isolated subgraphs without relying on unverified parallel `error_handler` behavior).
   - Add closed `v1alpha8` manifest `orchestration.roles` and allowlisted `worker.config.execution_profiles` (`ArtifactGenerator` + SDK bootstrap).
   - Generalize `cortex/task_dag.py` to validated inline `TaskDagPlan`/`TaskSpec` execution + declarative `type: parallel` (`N inputs × M models`) batch node, and delete legacy `SubAgentOrchestrator`/`SubAgentSpawner`/`SubAgentConfig`/`workflow_type="subagent"`.
2. **`BlackboardSticker/v1` active-cell menu & Router node admission (`DG-S1..S3`)**: `WriteBlackboard` sticker projection, metadata-only `ListBlackboardMetadata` RPC/SDK/tool, and compiled node `sticker_kind` admission.
3. **Pure `ADR-0016` Worker Durable DAG (`RouterGraphDagWorkflow`)**: Worker (`W-001` `PATH L` + `PATH T`) owns durable `TaskDagPlan` progression in `WorkflowRunRecord` and invokes stateless Router (`StreamAgent` / `ExecuteAgent`) as a fresh bounded `GraphRun` for each ready step (and invokes the registered planner graph when `FinalVerdict` requests replan), using closed non-secret delegation intents so Worker never mints or caches bearer tokens.

---

## Tasks in this milestone

### task: inline-dynamic-task-dag-parallel-node-and-manifest-roles

```yaml
task_ref: inline-dynamic-task-dag-parallel-node-and-manifest-roles
target: "Pin LangGraph 1.2, add manifest orchestration.roles & Worker execution profiles, generalize inline TaskDagPlan Send/Command execution + type: parallel (N x M) node, and delete legacy subagent stubs"
contract_revision: 2
depends_on: []
tags: [default]
scope:
  - services/router/pyproject.toml
  - packages/core/src/contextunity/core/manifest/
  - packages/core/src/contextunity/core/sdk/bootstrap/
  - services/router/src/contextunity/router/cortex/task_dag.py
  - services/router/src/contextunity/router/cortex/task_dag_runtime.py
  - services/router/src/contextunity/router/cortex/compiler/
  - services/router/src/contextunity/router/cortex/subagents/
  - services/router/tests/dag/
status: planned
invariants:
  - "INV-ROUTER-STATELESS-SEMANTIC-AUTHORITY"
  - "INV-NO-SYNTHETIC-SUBAGENTS"
acceptance_criteria:
  - "GIVEN LangGraph 1.2 pinned and manifest orchestration.roles referencing registered child graphs and allowlisted Worker profiles WHEN compiled and bootstrapped THEN unknown roles, raw workflow names, cycles, and undeclared toolkits reject fail-closed."
  - "GIVEN a validated inline TaskDagPlan or declarative type: parallel (N x M) manifest node WHEN executed in one bounded GraphRun THEN ready tasks fan out via Send, merge deterministically via CoordinationFrame/PassByRef, and emit a FinalVerdict."
  - "GIVEN the codebase after cleanup WHEN searched for SubAgentOrchestrator, SubAgentSpawner, or workflow_type='subagent' THEN zero synthetic subagent stubs remain."
subtasks:
  - subtask_ref: langgraph-1-2-pin-and-manifest-orchestration-roles
    title: "Pin LangGraph 1.2 with compatibility regressions and add v1alpha8 orchestration.roles + Worker execution_profiles schema/bootstrap"
  - subtask_ref: generic-inline-task-dag-and-parallel-batch-node
    title: "Implement generic inline TaskDagPlan Send/Command scheduler and make_secure_node type: parallel (N x M) executor"
  - subtask_ref: retire-legacy-subagent-stubs
    title: "Delete SubAgentOrchestrator, SubAgentSpawner, unenforced SubAgentConfig fields, and workflow_type='subagent'"
```

### task: blackboard-sticker-menu-and-router-admission

```yaml
task_ref: blackboard-sticker-menu-and-router-admission
target: "Ship BlackboardSticker/v1 write projection, metadata-only ListBlackboardMetadata RPC/SDK/tool, and Router compiler node admission over declared sticker_kind (DG-S1..S3)"
contract_revision: 2
depends_on:
  - inline-dynamic-task-dag-parallel-node-and-manifest-roles
tags: [default]
scope:
  - packages/core/protos/brain.proto
  - packages/core/src/contextunity/core/sdk/clients/brain/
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
contract_revision: 2
depends_on:
  - inline-dynamic-task-dag-parallel-node-and-manifest-roles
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
