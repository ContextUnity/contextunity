---
title: "The Rescan Rule"
doc_type: architecture
---

# The Rescan Rule

To prevent AI hallucination, context drift, and executing "from memory", all agents must follow the **Rescan Rule** before starting any new phase, milestone, or significant task.

## Mandatory Rescan Checklist

Before writing any code or modifying architecture, you MUST:

1. **[ ] Check the Source Authority Stack:** Review `docs/architecture/source_authority.md` to remember conflict resolution rules.
2. **[ ] Re-read Task Scope:** Review the current task requirements and recorded constraints.
3. **[ ] Re-read Architecture:** Check the relevant accepted ADRs and current architecture pages.
4. **[ ] Re-read Original Documentation:** If touching a specific service (e.g., Router, Brain), read the relevant `.agents/skills/` or `docs/` reference.
5. **[ ] Inspect the Code:** Use repository search/read tooling (for agent
   sessions, `lean-ctx -c`) on the actual target files. Never assume the
   codebase perfectly matches the documentation without checking.

## Recording the rescan

Record relevant findings in the current work record.

```markdown
### Rescan Trace: [Task ID / Date]
- [x] Read task requirements
- [x] Read relevant ADRs and architecture pages
- [x] Verified Canonical Vocabulary
- [x] Inspected actual code state for: `[list of files/modules checked]`
- **Findings:** `[Any discrepancies found between docs and code]`
```
