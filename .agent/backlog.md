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
Location: services/contextbrain/src/contextbrain/core/tokens.py:67, services/contextrouter/src/contextrouter/core/tokens.py:68
Priority: low
Status: won't fix
Description: Near-identical AccessManager dataclass in both services; both delegate to TokenBuilder. Logic is ~95% shared. However, AccessManager depends on service-specific `config.security.policies` — pulling it into contextcore would violate Core's "zero business logic" rule. ~80 lines of stable, rarely-changing code. Acceptable duplication.
