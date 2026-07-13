---
name: handoff
description: "Use this skill when finishing a coding task, preparing to end the turn, or handing off work to a new agent session, to sync logs, checklists, and MemPalace memory."
---

# Handoff Skill

Use this skill at the end of every significant task or session before concluding.

## 0. Honesty gate (before claiming done)

Against [TASK_DEFINITION_OF_DONE.md](../../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md):

- [ ] Runtime path + gate exist if the task claimed product behavior
- [ ] Planner task blockers are empty **or** status stays open/`todo`
- [ ] Do **not** write “milestone done” if architecture layers are missing
- [ ] Prefer “open: missing X” over “done with optional follow-up that is actually required”

If DoD fails, handoff must state **not done** and list blockers in the planner task file.

## 1. Write Handoff Summary
Update `.agents/agent-run.md`:
- Set `handoff` field with a concise summary of what was done, decisions made, and next actions.
- Keep the summary factual and useful for the next agent session.

## 2. Sync Files & Repository Map
If files were added, moved, or deleted during the task, invoke the `mempalace-files-changed` skill.

## 3. Log Diary
Call `mempalace_diary_write` with `agent_name="contextunity"`, topic `handoff`, and an AAAK-format summary.

## 4. Reset Session State
Reset `.agents/agent-run.md` to idle:
```yaml
---
status: idle
task: ""
skills: []
step: ""
changes: []
handoff: ""
---
```
