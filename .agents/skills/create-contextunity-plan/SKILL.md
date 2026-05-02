---
name: create-contextunity-plan
description: "MANDATORY: Use for complex tasks. Defines the strict boundaries for storing plans in docs/plans/ and enforces embedding actionable, detail-rich ToDo checklists directly into the plan rather than in external trackers."
---

# Structured Planning & Execution

## Overview
This skill defines the mandatory lifecycle for multi-step tasks, refactoring, or cross-service integrations. All planning must be transparent, detail-rich, and contain the execution ToDo checklist directly inside the Master Plan document.
**No external `.agent/todo.md` files are allowed.**

## When to Activate
1. You identify a task requiring 3+ steps spanning multiple components.
2. The user explicitly requests a plan.
3. You are refactoring structural architecture (e.g. gRPC payloads).

## 1. Directory Structure Boundaries (Where to save plans)
Plans are saved strictly inside the `docs/plans/` directory taxonomy. Under no circumstances should plans be saved in `.agents/` or `services/`.
- `docs/plans/_infra/` (Deployment, Git Hooks, GitHub Actions, DB init)
- `docs/plans/_system/` (Cross-cutting concerns, Monorepo rules, Agent capabilities)
- `docs/plans/<service_name>/` (e.g. `core`, `router`, `brain`, `commerce`, `view`)
- **Archiving**: Once completed, the plan MUST be moved into the `done/` folder inside its respective directory (e.g. `docs/plans/router/done/high_mcp_integration.md`).
- **Naming**: `[priority]_[action_or_domain].md` (e.g., `high_add_vector_retrieval.md`).

## 2. Generate Master Plan (The Contract)
Write the Master Plan into the correct path. The plan MUST contain explicit context, dependencies, and an actionable execution checklist.

**Mandatory Plan Blueprint:**
```markdown
# [Feature Name]
**Initiative**: [Scope / Directory]
**Priority**: [High/Med/Low]
**Status**: 📋 Planning

## 1. Context & Goal
- What are we building or modifying? Example: "Migrate the database to PostgreSQL 16."
- **Rationale & Impact (MANDATORY)**: WHY are we doing this? Describe the specific value, performance gains, stability improvements, or technical debt removal. Do not just state *what*, explain *why*.

## 2. Boundaries & Invariants
- Which files are affected? What existing contracts (e.g., tokens, protocols) must not be broken?

## 3. Execution Steps (Embedded ToDo)
Write the actionable checklist directly here. Include precise commands and code snippets where possible. Ensure you detail *why* each step is performed. Use checkboxes `[ ]`. Update them to `[x]` as you progress.
- [ ] **Phase 1: Configure Environment** (Modifying `config.toml` because it standardizes connection pools).
- [ ] **Phase 2: Database Migration** (Running `alembic upgrade head`).
- [ ] **Phase 3: Documentation** (Update Astro docs, README.md, AGENTS.md, and skills to reflect changes).

## 4. User Review Required
> [!IMPORTANT]
> Summarize any high-risk changes or boundary crossings here. Ask the user for explicit approval on this plan.
```

## 3. Present & Wait
Show the plan path and summary to the user.
**Stop and explicitly ask for approval.** Do not write application code until the user approves the plan.

## 4. Execute
Follow the embedded checklist in your plan file. Check off the boxes `[x]` step-by-step. Use TDD strictly. Run verifications. 

## 5. Close
Upon completion:
1. Ensure all `[x]` are logged in the plan.
2. Provide a Walkthrough summary to the user.
3. **Update Documentation**: Ensure all relevant documentation artifacts (Astro site, README.md, AGENTS.md, skills) accurately reflect the completed work.
4. Use file move (e.g. Git or Bash) to move the plan to its `/done/` subfolder.
5. **MemPalace Hygiene (MANDATORY)**: Because you just moved the plan file to `/done/` (and potentially reorganized code files during execution), you MUST run `python3 .agents/skills/mempalace-files-changed/scripts/mempalace_sync.py` to purge dead paths. Then use `mcp_mempalace_mempalace_add_drawer` to index the relocated plan and any newly created documentation.