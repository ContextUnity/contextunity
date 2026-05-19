---
name: verification-before-completion
description: Use when about to claim work is complete, fixed, or passing, before committing or creating PRs - requires running verification commands and confirming output before making any success claims; evidence before assertions always.
---

# Agent Workflow & Orchestration Rules

These rules govern HOW the agent works — planning, delegation, self-improvement, and verification.

## 1. Planning Mode (MANDATORY for complex tasks)

**Rule**: Any task with **3+ steps** MUST begin with a plan before execution.

### Procedure
1. **Analyze** the request — execute the `contextunity-rescan-rule` skill to enforce the Source Authority Stack and verify canonical context. Then identify scope, affected files, services, and risks.
2. **Write** a plan in `.agent/todo.md` (create if missing):
   ```markdown
   ## Task: <title>
   Date: <ISO date>
   Scope: <files/services affected>
   Risk: low | medium | high

   ### Steps
   - [ ] Step 1: ...
   - [ ] Step 2: ...
   - [ ] Step 3: ...

   ### Risks & Mitigations
   - Risk: ... → Mitigation: ...
   ```
3. **Show** the plan to the user and wait for approval before executing.
4. **Update** checkboxes as steps complete.
5. After completion, **summarize** what was done in a high-level reply.

### Exceptions (no plan needed)
- Simple typo fixes
- Answering knowledge questions
- Single-file, single-change edits (< 3 steps)

## 2. Sub-Agent Delegation Strategy

Use browser_subagent and parallel tool calls to preserve context window.

### When to Delegate
- **Research tasks**: "Find all usages of X across the codebase"
- **Parallel analysis**: Reading multiple files simultaneously
- **Repetitive operations**: Applying the same change to 5+ files

### Delegation Quality
Every delegation MUST define:
1. **Clear task** — what to do
2. **Return criteria** — when to stop and what to report back
3. **Expected output format** — structured data, not prose

```
❌ BAD:  "Research how auth works"
✅ GOOD: "Find all files importing from contextunity.core.tokens.
         Return: list of (file_path, imported_names, usage_context).
         Stop after scanning services/ directory."
```

## 3. Verification Before Completion (MANDATORY)

**NEVER mark a task as done without verification.**

### Verification Checklist
1. **Tests pass** — `uv run pytest` for affected services
2. **Linting clean** — `uv run ruff check .` shows no new errors
3. **Diff review** — mentally review the aggregate diff for consistency
4. **Architecture conformance** — `uv run pytest tests/test_architecture_conformance.py` if touching imports/protos
5. **No regressions** — verify adjacent functionality still works

### If verification fails
- Fix the issue immediately
- Re-verify
- Only after green status, report completion

## 4. Autonomous Bug Fixing

When encountering errors during task execution:

1. **Read the full traceback** — don't guess from the first line
2. **Identify root cause** — not symptoms. Ask "why does this happen?" at least twice
3. **Check if it's a known pattern** — search `rules/`, skills, and KI summaries
4. **Fix the root cause** — not a workaround
5. **Verify the fix** — run tests

### Loop Protection
If the same error recurs **3 times** after attempted fixes:
- **STOP** and report to the user
- Provide: error, attempted fixes, hypothesis for root cause
- Ask for guidance

## 5. Elegance Requirement

Before committing to an implementation, ask:

> "Is this the simplest correct solution, or am I introducing unnecessary complexity?"

### Decision Framework
| Question | If NO → |
|----------|---------|
| Can a junior dev understand this in 5 min? | Simplify |
| Does it follow existing patterns in the codebase? | Align with conventions |
| Are there fewer than 3 new abstractions? | Reduce indirection |
| Does it solve the problem without side effects? | Narrow the scope |

**NEVER** apply "hacky fixes" like:
- `# TODO: fix this later` without recording in `.agent/backlog.md`
- `try: ... except: pass`
- Monkey-patching
- Duplicate code instead of refactoring

## 6. Regression Analysis (MANDATORY before large refactors)

Before any change touching **3+ files** or **core infrastructure**:

1. **Map dependencies** — which services/modules depend on the code being changed
2. **Identify test coverage** — are there tests for the affected paths?
3. **Assess blast radius** — rate: Low (1 service) / Medium (2-3 services) / High (4+ or proto changes)
4. **Plan rollback** — know what "undo" looks like before starting

### Proto changes are HIGH risk by default
Any change to `protos/` files affects ALL downstream services. See `ContextCore` rules.

## 7. Task Progress Documentation

After every significant step:
1. **Update** `.agent/todo.md` with completed checkbox
2. **Brief summary** to the user — what was done, what's next
3. If switching between sub-tasks, **state the context switch explicitly**

## 8. Context Unity Specific: Service Start Verification

When working on service-level changes, verify the service starts:
```bash
# Standard start pattern for all services
cd services/<name>
uv run python -m <name>
```

If the service fails to start after your changes — this is a **blocking issue**. Fix before proceeding.
