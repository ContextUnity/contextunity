---
name: handoff
description: "Use this skill when finishing a coding task, preparing to end the turn, or handing off work to a new agent session, to sync logs, checklists, and MemPalace memory."
---

# Handoff Skill

Use this skill at the end of every significant task or session before concluding.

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
