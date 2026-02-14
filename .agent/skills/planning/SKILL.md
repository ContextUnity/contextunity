---
name: Planning Mode
description: How to enter planning mode and manage task execution plans
---

# Planning Mode Skill

Use this skill when a task has 3+ steps and requires structured execution.

## When to Activate

Automatically activate when:
- The request involves multiple files or services
- The request requires sequential steps with dependencies
- The request involves refactoring, migration, or architecture changes
- The user explicitly asks for a plan

## Planning Procedure

### Step 1: Analyze Scope

Before writing a plan, gather information:

```
1. What files/services are affected?
2. What are the dependencies between changes?
3. What tests exist for the affected code?
4. What is the blast radius? (Low/Medium/High)
5. Are there relevant KIs or lessons.md entries?
```

### Step 2: Write Plan to .agent/todo.md

Create or update `.agent/todo.md`:

```markdown
## Task: <Descriptive Title>
Date: 2026-02-14
Status: 🔄 In Progress
Complexity: Simple | Medium | Complex | Critical
Blast Radius: Low (1 service) | Medium (2-3) | High (4+)

### Context
Brief description of why this task exists and what it aims to achieve.

### Pre-flight Checks
- [ ] Read relevant KIs
- [ ] Check .agent/lessons.md for related learnings
- [ ] Identify affected test suites
- [ ] Assess regression risk

### Steps
- [ ] Step 1: <description>
  - Files: `path/to/file.py`
  - Risk: low
- [ ] Step 2: <description>
  - Files: `path/to/other.py`
  - Depends on: Step 1
  - Risk: medium
- [ ] Step 3: Verify
  - Run: `uv run pytest tests/`
  - Check: services start correctly

### Risks & Mitigations
| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| Breaking existing tests | Medium | High | Run full test suite before and after |
| Proto compatibility | Low | Critical | Add fields as optional only |

### Completion Criteria
- [ ] All tests pass
- [ ] Linting clean
- [ ] User acknowledged summary
```

### Step 3: Present Plan

Show the plan to the user with:
1. Summary of what will happen
2. Risk assessment
3. Estimated number of steps
4. Request for approval

### Step 4: Execute

Work through the plan step by step:
1. Check off completed items in .agent/todo.md
2. After each major step, provide brief status update
3. If a step fails, document why and adjust plan
4. If scope changes, update plan and re-confirm with user

### Step 5: Close

When all steps are done:
1. Mark task as ✅ Complete in .agent/todo.md
2. Provide completion summary
3. Move any discovered tech debt to .agent/backlog.md
4. Record lessons in .agent/lessons.md if applicable

## File Locations

| File | Purpose |
|------|---------|
| `.agent/todo.md` | Active task plans |
| `.agent/backlog.md` | Discovered tech debt and future work |
| `.agent/lessons.md` | Categorized learnings from mistakes |

## Integration with ContextUnity

### Service-level tasks
When working on a specific service, also check:
- `services/<name>/AGENTS.md` — service-specific context
- `services/<name>/tests/` — existing test coverage
- `.agent/skills/<name>_ops/SKILL.md` — operational procedures

### Cross-service tasks
For tasks touching multiple services:
1. Start with `tests/test_architecture_conformance.py` to understand constraints
2. Check `rules/service-integration-rules.md` for integration patterns
3. Plan proto changes FIRST (they affect everything downstream)
