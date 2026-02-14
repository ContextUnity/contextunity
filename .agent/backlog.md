# 📋 Task Backlog

Technical debt, improvements, and future work items discovered during development.

## Format

```markdown
## Tech Debt: <title>
Date discovered: <ISO date>
Location: <file:line or module>
Priority: low | medium | high
Status: open | in-progress | done
Description: ...
Suggested fix: ...
```

---

<!-- Add backlog items below this line -->

## Tech Debt: Migrate remaining `logging.getLogger` to `get_context_unit_logger`
Date discovered: 2026-02-14
Location: Multiple files across contextzero, contextview, contextshield, contextworker, contextbrain
Priority: medium
Status: open
Description: ~50+ files still use `logging.getLogger(__name__)` instead of `get_context_unit_logger(__name__)` from ContextCore. This bypasses trace_id propagation and structured logging.
Suggested fix: Batch replace `import logging` + `logging.getLogger(__name__)` with `from contextcore import get_context_unit_logger` + `get_context_unit_logger(__name__)` per service.
