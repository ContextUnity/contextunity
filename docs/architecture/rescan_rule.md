# The Rescan Rule

To prevent AI hallucination, context drift, and executing "from memory", all agents must follow the **Rescan Rule** before starting any new phase, milestone, or significant task.

## Mandatory Rescan Checklist

Before writing any code or modifying architecture, you MUST:

1. **[ ] Check the Source Authority Stack:** Review `docs/architecture/source_authority.md` to remember conflict resolution rules.
2. **[ ] Re-read Target Phase Doc:** Scan `planner/roadmap/phase-XX/phase-XX.md` and the current `milestone.md`.
3. **[ ] Re-read Active Plan:** If executing a specific plan, read the file in `planner/plans/active/` to ensure you understand the boundaries.
4. **[ ] Re-read Original Documentation:** If touching a specific service (e.g., Router, Brain), read the relevant `.agents/skills/` or `docs/` reference.
5. **[ ] Inspect the Code:** Run `mcp_lean-ctx_ctx_search` or `mcp_lean-ctx_ctx_read` on the actual target files to see their *current* state. Never assume the codebase perfectly matches the documentation without checking.

## Updating `planner/roadmap/progression.md` (The Rescan Trace)

You must leave a trace that you performed the rescan. Update the `planner/roadmap/progression.md` (or the local phase tracker) with the following block before proceeding:

```markdown
### Rescan Trace: [Task ID / Date]
- [x] Read Phase document (Phase XX)
- [x] Read Active Plan (Plan Name)
- [x] Verified Canonical Vocabulary
- [x] Inspected actual code state for: `[list of files/modules checked]`
- **Findings:** `[Any discrepancies found between docs and code]`
```
