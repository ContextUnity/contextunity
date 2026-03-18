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

## Tech Debt: Duplicate AccessManager class (Brain ↔ Router)
Date discovered: 2026-03-18
Location: services/contextbrain/src/contextbrain/core/tokens.py:67, services/contextrouter/src/contextrouter/core/tokens.py:68
Priority: low
Status: open
Description: Near-identical AccessManager dataclass in both services; both delegate to TokenBuilder. Brain has a legacy verify_envelope_write alias (used in gcs.py, postgres/provider.py, flow_manager.py). Logic is ~95% shared.
Suggested fix: Consolidate into contextcore.tokens.AccessManager with an optional service-specific config injector. Requires updating all callsites.
