---
id: R-203
title: Coding-Graph Runtime Handles, ACP v1/v2 Protocol Adapter, and Work-Plan Projector
doc_type: contract
status: planned
services:
- router
- core
- cli
release: '0.9'
depends_on:
- R-201
- P-204
guidance:
  hitl: pro
owners:
- packages/core/src/contextunity/core/sdk/acp.py
- services/router/src/contextunity/router/modules/protocols/acp/
- services/router/src/contextunity/router/cortex/coding_graph/
- packages/cli/src/contextunity/cli/commands/acp.py
- services/router/src/contextunity/router/service/acp_rpc.py
- services/router/tests/acp/
- packages/cli/tests/test_acp_cli.py
invariants:
- 'INV-ACP-ADAPTER-ONLY: ACP v1/v2 acts strictly as a transport adapter and projector over Router ProjectRuntime/GraphInstance/Invocation handles; ACP session identity never scopes Brain memory or replaces verified Git/worktree workspace identity.'
- 'INV-ACP-CAPABILITY-BOUNDARY: Coding/development graphs (such as classic-coding) launched over ACP inherit explicit project/tenant/resource ContextToken envelopes; commands, MCP tools, and platform tools are admitted explicitly and never inferred from ACP connection state.'
- 'INV-ACP-WORKPLAN-DETERMINISTIC: Graph-owned work.plan slots and usage_update events project stable logical IDs, dependencies, status, token/cost accounting, and terminal/diff/attempt evidence refs deterministically across reconnects.'
- 'INV-ACP-ASSISTIVE-ONLY: Per ADR-0012, coding graphs launched over ACP in 0.9 run in assistive decision authority: they read the verified workspace and return proposed diffs and commands to the ACP client, and Router executes no generated command, script, or workspace write. Delegated execution waits for the S-202 Constitution verdict and the W-102 sandbox and needs its own milestone.'
---

# Coding-Graph Runtime Handles, `ACP` v1/v2 Protocol Adapter, and Work-Plan Projector

## Outcome and Purpose

Deliver the coding-graph runtime handle seam (`Bootstrap A/C` from `Forge Development Graph`, while `Bootstrap B/D` external review & opt-in `acdd-development` fixed graph stay tracked in `BKL-ROUTER-005`) and the Agent Client Protocol (`ACP` v1 baseline + v2 projection compatibility) ingress for Zed, IDEs, and external coding agents:

1. **`ProjectRuntime` / `GraphInstance` / `Invocation` handles & baseline `classic-coding` graph**: bind verified local Git/worktree identities and `runtime.forge` resource envelopes without creating legacy Python ACDD orchestration state.
2. **`ACP` v1/v2 session adapter, `work.plan` projector, & `usage_update` accounting**: project graph-owned `work.plan`, diff, terminal artifacts, and `RunRecorder` token/cost updates deterministically across local reconnects with a CLI launcher.

Execution posture: [ADR-0012](../../adr/0012-aot-before-l3-autonomy.md) requires
compile/verify gates before agent-generated code executes. The Shield
Constitution gate ([S-202](../shield/S-202-constitution-lab-artifact-gate.md), `0.10`) and
the sandbox ([W-102](../worker/W-102-worker-sandman-ephemeral-sandbox.md), `0.11`) ship
later, so this milestone stays assistive: the ACP client (the human's IDE)
decides whether to apply a proposed diff or run a proposed command. Terminal
artifacts are the client's own terminal output relayed back as evidence.

Sibling boundary: the ContextUnity ACDD repository ships its own ACP surface for
ACDD task operations. That surface is ACDD-owned and independent; this adapter
serves registered ContextUnity coding graphs only, and the two share no code.

---

## Tasks in this milestone

### task: coding-graph-handles-and-acp-session-adapter

```yaml
task_ref: coding-graph-handles-and-acp-session-adapter
target: "Implement ProjectRuntime/GraphInstance/Invocation workspace handles, fixed classic-coding template, and ACP v1/v2 ingress adapter with usage_update projection"
contract_revision: 3
depends_on:
  - R-201
  - P-204
tags: [default]
scope:
  - packages/core/src/contextunity/core/sdk/acp.py
  - services/router/src/contextunity/router/cortex/coding_graph/
  - services/router/src/contextunity/router/modules/protocols/acp/
  - services/router/src/contextunity/router/service/acp_rpc.py
  - services/router/tests/acp/
status: planned
invariants:
  - "INV-ACP-ADAPTER-ONLY"
  - "INV-ACP-CAPABILITY-BOUNDARY"
  - "INV-ACP-ASSISTIVE-ONLY"
acceptance_criteria:
  - "GIVEN a classic-coding graph producing a command, script, or file write WHEN run over ACP THEN Router returns it to the client as a proposal and executes nothing in the workspace or on the host."
  - "GIVEN an ACP v1 or v2 client connecting to a registered coding graph (classic-coding) WHEN a session starts or switches local checkout THEN Router resolves a verified workspace binding into ProjectRuntime/GraphInstance/Invocation handles without scoping Brain memory by ACP session ID."
  - "GIVEN a client requesting unapproved commands/tools over ACP WHEN evaluated THEN the adapter rejects fail-closed under the bound ContextToken capability envelope, and valid runs emit accurate ACP usage_update accounting."
subtasks:
  - subtask_ref: project-runtime-handles-and-classic-coding-graph
    title: "Add ProjectRuntime/GraphInstance/Invocation workspace handles and baseline read/scoped classic-coding graph template"
  - subtask_ref: acp-transport-and-usage-projection
    title: "Implement ACP v1/v2 session adapter, explicit capability envelope checks, and RunRecorder usage_update projection"
```

### task: acp-workplan-projector-and-cli-entrypoint

```yaml
task_ref: acp-workplan-projector-and-cli-entrypoint
target: "Implement deterministic graph-owned work.plan, diff, and terminal artifact projector for ACP and expose local CLI launcher"
contract_revision: 2
depends_on:
  - coding-graph-handles-and-acp-session-adapter
tags: [default]
scope:
  - services/router/src/contextunity/router/modules/protocols/acp/
  - services/router/src/contextunity/router/cortex/coding_graph/
  - packages/cli/src/contextunity/cli/commands/acp.py
  - services/router/tests/acp/test_workplan_projector.py
  - packages/cli/tests/test_acp_cli.py
status: planned
invariants:
  - "INV-ACP-ADAPTER-ONLY"
  - "INV-ACP-WORKPLAN-DETERMINISTIC"
acceptance_criteria:
  - "GIVEN a running coding graph emitting work.plan, diff, and terminal artifact updates WHEN projected over ACP and reconnected locally THEN logical task IDs, dependencies, statuses, and evidence refs replay deterministically."
subtasks:
  - subtask_ref: workplan-and-artifact-projector
    title: "Add closed work.plan state slot and deterministic ACP update/diff/terminal projector"
  - subtask_ref: cli-acp-launcher-and-tests
    title: "Add operator-local CLI ACP entrypoint and reconnect/fail-closed contract tests"
```
