# Workflow: Promoting Plans to Linear Issues

This workflow describes the process of translating approved architectural plans from `planner/plans/active/` into actionable Linear issues and planner roadmap tasks.

## When to Run

Run this workflow when:
- The user has reviewed and approved an architectural plan file.
- The checklist is ready to be scheduled and assigned in Linear.

## Steps

### 1. Task Decompositions
- Split the approved plan checklist into concrete, standalone execution tasks.
- Ensure each task targets a single service, module, or boundary.

### 2. File Creation
Create task files under the current phase's roadmap directory:
- **Path**: `roadmap/phase-XX/tasks/cu-XXX-{short-slug}.md`
- **Template**:
  ```markdown
  # CU-XXX: [Title]
  - **Milestone**: [Snapshot link]
  - **Status**: 📋 Todo
  
  ## Objective
  ...
  
  ## Acceptance Criteria
  ...
  ```

### 3. Linear Issue Generation
Use the `save_issue` MCP tool (from linear-mcp-server) to sync the tasks:
- **Title**: `CU-XXX: [Title]`
- **Team**: The correct team identifier.
- **Project**: The name/id of the current phase project.
- **Description**: Include the task's objective, acceptance criteria, and link to the planner task file.
- Update the created Linear Issue IDs in the task files and parent plans.
