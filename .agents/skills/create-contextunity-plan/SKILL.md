---
name: create-contextunity-plan
description: "MANDATORY: Use for complex tasks, architectural decisions, and cross-service work. Creates plans in planner/plans/ — active/ for near-term, backlog/ for deferred. Plans embed actionable checklists and must reference phase docs and Linear milestones."
---

# Structured Planning & Execution for ContextUnity

## Overview

This skill defines the mandatory lifecycle for creating plans in the ContextUnity Planner.

**All plans live in `planner/plans/`**, not in `.agents/` or `services/`.
Plans contain the full context, rationale, and embedded execution checklist.
**No external `.agent/todo.md` files.**

## When to Activate

1. Task requires 3+ steps spanning multiple services or phases
2. User explicitly requests a plan
3. Architectural decision with cross-service impact
4. Refactoring structural contracts (gRPC, protocols, data models)
5. Feature that spans Phase 0–10 roadmap

## 1. Directory Structure — Where Plans Live

```
planner/plans/
├── active/                         ← Near-term work (may become Linear)
│   ├── H-platform-...md           ← High priority platform plans
│   ├── H-router-...md
│   ├── H-brain-...md
│   └── extensions/                 ← Extension plans (do not obscure core path)
├── backlog/
│   ├── deferred/                   ← Formed plans, not current
│   ├── ideas/                      ← Early sketches
│   └── research/                   ← Investigations
└── complete/                       ← Archived plans by area
    └── <area>/                     ← e.g. router, brain, platform
```

**Choose the right location:**
- `active/` — near-term, user wants execution soon, or needs Linear conversion
- `backlog/deferred/` — valid plan but not current focus
- `backlog/ideas/` — early stage, design sketches
- `backlog/research/` — investigation, comparison, review

## 2. Filename Convention

```
{priority}-{area}-{short-name}.md
```

Priority: `U-` (urgent), `H-` (high), `M-` (medium), `L-` (low), `R-` (research)

Example: `H-platform-contextunity-master-roadmap.md`

## 3. Required Frontmatter

```yaml
---
title: "Readable title"
priority: high          # urgent | high | medium | low | research | none
area: router            # router | platform | brain | shield | worker | forge | extensions | commerce
status: active          # active | backlog | complete
kind: plan              # plan | idea | research
source_path: ...        # original source if migrated (optional)
---
```

## 4. Master Plan Blueprint

```markdown
# [Feature Name]
**Initiative**: [Scope / Directory]
**Priority**: [High/Med/Low]
**Status**: 📋 Planning
**Phase**: [Phase 0–10 or cross-phase]

## 1. Context & Goal
- What are we building or modifying?
- **Rationale & Impact (MANDATORY)**: WHY? Value, performance, stability, debt removal.
  Explain *why*, not just *what*.

## 2. Boundaries & Invariants
- Which files and services are affected?
- What existing contracts (tokens, gRPC, protocols) must not break?
- Link relevant phase doc: `roadmap/phase-XX/phase-XX.md`

## 3. Execution Steps (Embedded ToDo)
Checklist with precise commands and code snippets. Use `[ ]` unchecked.
**MANDATORY**: Every feature execution MUST follow the **ACDD Loop** (Agentic Contract-Driven Development). Include these steps for each feature:
- [ ] **Golden Scenario**: Define observable success (test or acceptance scenario).
- [ ] **Contract**: Document goal, inputs, outputs, invariants, and permissions.
- [ ] **Interface**: Define CLI command, API endpoint, or UI action.
- [ ] **Agent Skill**: Create/update a `.agents/skills/` doc for how agents should use this feature.
- [ ] **Development**: Write code (TDD) until the golden scenario passes.

## 4. Related Tasks
Link Linear tasks or planner task docs:
- `roadmap/phase-00/tasks/cu-XXX-*.md`
- Linear issues

## 5. User Review Required
> [!IMPORTANT]
> Summarize high-risk changes or boundary crossings.
> Ask for explicit approval before writing code.
```

## 5. Present & Wait

Show the plan path and summary. **Stop and ask for approval.**
Do not write implementation code until the plan is approved.
> **MANDATORY:** Before creating any plan, you MUST execute the `contextunity-rescan-rule` skill to verify your context against the canonical architecture.

## 6. Execute

Follow the embedded checklist. Check off `[x]` as you progress.
Use TDD. Run verifications. Reference phase and Linear docs as you go.

## 7. Promote to Linear (if needed)

Only from `plans/active/`:

1. Split plan into concrete phase tasks
2. Create Linear issues under the current phase project
3. Link Linear issue IDs in the plan's `# Related Tasks` section
4. Update plan status to `complete` when done

## 8. Close

1. All `[x]` checked — execution complete
2. Provide walkthrough summary to user
3. **Update docs**: phase doc, milestone, relevant reference
4. **Move to archive**: `planner/plans/complete/<area>/`
5. **MemPalace sync** (if paths changed):
   ```bash
   python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py
   ```

---

## Quick Reference

| Plan Type        | Location                                      |
|------------------|-----------------------------------------------|
| Near-term        | `planner/plans/active/`                       |
| Deferred         | `planner/plans/backlog/deferred/`             |
| Ideas            | `planner/plans/backlog/ideas/`                 |
| Research         | `planner/plans/backlog/research/`              |
| Completed        | `planner/plans/complete/<area>/`              |

| URL Route        | Pattern                                       |
|------------------|-----------------------------------------------|
| Active plan      | `/plans/active/<area>/H-*-*.md`              |
| Phase doc        | `/phase-00/phase-00.md`                       |
| Milestones       | `/phase-00/milestones.md`                     |
| Tasks            | `/phase-00/tasks/cu-XXX-*.md`                |

For full routing and structure details, see `planner/AGENTS.md`.