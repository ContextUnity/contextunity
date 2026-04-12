---
name: Structured Planning
description: "MANDATORY: Use when user requests a plan or a task has 3+ steps. Generates plans in docs/plans/ and manages execution via .agent/todo.md. Do NOT use the built-in Planning Mode — use THIS skill instead."
---

# Planning & Execution Orchestrator

## Overview
This skill defines the mandatory lifecycle for handling multi-step tasks, refactoring, architecture changes, or cross-service integrations. It ensures that every change is thoroughly planned, verified via TDD, executed sequentially, and safely closed.

Assume the executing agent needs exact commands, explicit file paths, and zero placeholders. DRY. YAGNI. Frequent commits.

## When to Activate (Trigger Conditions)
Activate this skill AUTOMATICALLY when:
1. **Explicit User Request:** The user explicitly asks to "create a plan", "plan this out", or "write an implementation plan".
2. **Multi-Step Complexity:** The request requires 3+ sequential steps with dependencies.
3. **Cross-Boundary Impact:** The task touches multiple services or requires `contextcore/protos/` modifications.
4. **Refactoring/Architecture:** The task involves migrating, refactoring, or fundamentally changing how a component works.

---

## Planning Procedure

### Step 1: Analyze Scope (Discovery)
Gather information and map out boundaries:
1. **Affected files/services:** Which services are touched?
2. **ContextUnity Invariants:** Check `services/<name>/AGENTS.md` for service-specific context. For cross-service tasks, plan `.proto` changes FIRST.
3. **Historical Context:** Check `.agent/lessons.md` for related learnings.
4. **400-Line Code Scale:** If modifying a file pushes it over 400 lines, include a refactoring step to split it.

### Step 2: Generate Master Plan
Create the canonical implementation plan document. 
**Save Location Rules:**
- Service-specific plans: `plans/<service>/<priority>_<feature_name>.md` (e.g., `plans/router/high_mcp_integration.md`).
- Infrastructure / System / Cross-cutting plans: `plans/unity/<priority>_<feature_name>.md`.
*(Note: Never save plans under `services/` or `docs/`)*.

**Plan Header Format:**
```markdown
# [Feature Name]
**Status** : 📋 Planning
**Created** : YYYY-MM-DD
**Priority** : [HIGH/MEDIUM/LOW]
**Scope** : [Service Name or Cross-cutting]

**Goal:** [One sentence describing what this builds]
**Architecture:** [2-3 sentences about approach, referencing ContextUnit/SharedConfig where applicable]
---
```

### Step 3: Populate Execution Tracker
Overwrite `.agent/todo.md` with the actionable, bite-sized TDD steps derived from the Master Plan. **Every step must contain actual code, exact `uv run` commands, and expected outputs. NO PLACEHOLDERS.**

```markdown
## Task: <Descriptive Title>
Date: YYYY-MM-DD
Status: 📋 Planning | 🔄 In Progress | ✅ Complete
Blast Radius: Low (1 service) | Medium (2-3) | High (4+)

### Pre-flight Checks
- [ ] Read relevant `services/<name>/AGENTS.md`
- [ ] Assess regression risk

### Execution Steps
#### Phase 1: [Component Name]
**Files:** Create/Modify `services/<service>/src/...`

- [ ] **Step 1: Write the failing test** (include EXACT code)
- [ ] **Step 2: Run test to verify it fails** (`uv run --package <service> pytest...`)
- [ ] **Step 3: Write minimal implementation** (include EXACT code)
- [ ] **Step 4: Run linters and tests to verify** (`uv run ruff check...`)
- [ ] **Step 5: Commit** (`git commit -m "feat(<service>): ..."`)
```

### Step 4: Present Plan & Request Approval
Show the Master Plan to the user. State:
1. Summary of what will happen.
2. Risk assessment & Blast radius.
3. Location of the saved Master Plan.
4. **"Please approve this plan so I can begin execution."**

### Step 5: Execute (Strict Verification)
Work through `.agent/todo.md` step by step:
1. **Never claim success without evidence:** You must run the exact `uv run pytest` and `uv run ruff` commands and read the output before checking off a step.
2. Update checkboxes in `.agent/todo.md`.
3. After each major phase, provide a brief status update.
4. If a step fails, diagnose, adjust the plan in `.agent/todo.md`, and re-verify.

### Step 6: Close & Retrospect
When all steps are done:
1. Mark the task as `✅ Complete` in `.agent/todo.md`.
2. Move the Master Plan to the `plans/<domain>/done/` directory.
3. Provide a concise completion summary to the user.
4. Move any discovered technical debt to `.agent/backlog.md`.
5. Record new systemic learnings in `.agent/lessons.md`.