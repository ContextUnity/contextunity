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

## Tech Debt: Duplicate AccessManager class (Brain ↔ Router)
Date discovered: 2026-03-18
Location: services/cu/brain/src/cu/brain/core/tokens.py:67, services/cu/router/src/cu/router/core/tokens.py:68
Priority: low
Status: won't fix
Description: Near-identical AccessManager dataclass in both services; both delegate to TokenBuilder. Logic is ~95% shared. However, AccessManager depends on service-specific `config.security.policies` — pulling it into contextcore would violate Core's "zero business logic" rule. ~80 lines of stable, rarely-changing code. Acceptable duplication.

## Tech Debt: Duplicate conversation history formatting (3 copies)
Date discovered: 2026-04-15
Location: platform_tools/router.py:_router_no_results_executor, rag_retrieval/generate.py:RAGStrategy._format_history, rag_retrieval/grounding.py:L142-161
Priority: low
Status: open
Description: Three copies of "format last N messages as `Role: content`" logic. Not a security issue, but violates DRY.
Suggested fix: Extract to `contextunity.router.cortex.utils.messages.format_conversation_history()` and reuse.

## Tech Debt: platform_tools/brain.py uses stdlib `logging` instead of `get_contextunit_logger`
Date discovered: 2026-04-15
Location: services/router/src/contextunity/router/cortex/graphs/compiler/platform_tools/brain.py:L11
Priority: medium
Status: done (2026-04-15)
Description: Pre-existing — all platform_tools files used `import logging` instead of `get_contextunit_logger`. Fixed in brain.py, shield.py, worker.py, zero.py, language.py.
