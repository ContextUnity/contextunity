# Workflow: Promoting Plans to Linear Issues

This workflow describes the process of translating approved architectural plans from `planner/plans/active/` into actionable Linear issues and planner roadmap tasks.

## When to Run

Run this workflow when:
- The user has reviewed and approved an architectural plan file.
- The checklist is ready to be scheduled and assigned in Linear.

## Steps

### 1. Task Decomposition
- Split the approved plan checklist into concrete, standalone execution tasks.
- Ensure each task targets a single service, module, or boundary.
- Reject promotion when the plan lacks a hard-security-contour inventory for
  path/file, event/log, tenant/auth/token, payload/PII/secrets, and external
  effects/egress. Each seam needs fail-closed ownership/tests or a concrete
  non-applicable rationale.

### 2. File Creation
Create task files under the current phase's roadmap directory:
- **Path**: `roadmap/phase-XX/tasks/cu-XXX-{short-slug}.md`
- **Template**: use
  [`planner/roadmap/TASK_ACDD_TEMPLATE.md`](../../../planner/roadmap/TASK_ACDD_TEMPLATE.md)
  without deleting `gate_contract: v1`, `security_gate: v1`, G0–G3, or the
  separate Final Security gate. Do not use a reduced Objective/Acceptance
  Criteria-only task shape.

### 3. Linear Issue Generation
Use the `save_issue` MCP tool (from linear-mcp-server) to sync the tasks:
- **Title**: `CU-XXX: [Title]`
- **Team**: The correct team identifier.
- **Project**: The name/id of the current phase project.
- **Description**: Include the task objective, execution gates, hard-security-contour inventory, and link to the planner task file.
- Update the created Linear Issue IDs in the task files and parent plans.
