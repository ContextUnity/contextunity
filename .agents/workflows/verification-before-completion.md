# Agent Workflow & Orchestration Rules

These rules govern how the agent works: planning, delegation, self-improvement, and verification.

## 1. Planning Mode (MANDATORY for complex tasks)

**Rule**: Any task with **3+ steps** MUST begin with a plan before execution.

### Procedure
1. **Analyze** the request — execute the `contextunity-rescan-rule` workflow to enforce the Source Authority Stack and verify canonical context. Identify scope, affected files, services, and risks.
2. **Write** a plan in `.agents/agent-run.md` (or the active plan markdown file under `planner/plans/active/` if the task is spawned from a planning session):
   Ensure `.agents/agent-run.md` has the title, goal, scope, active skills, steps/checklists, risks, and planned changes.
3. **Show** the plan to the user and wait for approval before executing.
4. **Update** checkboxes in `.agents/agent-run.md` and the active plan as steps complete.
5. After completion, **summarize** what was done in a high-level reply.

### Exceptions (no plan needed)
- Simple typo fixes
- Answering knowledge questions
- Single-file, single-change edits (< 3 steps)

## 2. Sub-Agent Delegation Strategy
Use parallel tool calls to preserve context window.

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

**Architecture DoD (mandatory):** follow [`planner/roadmap/TASK_DEFINITION_OF_DONE.md`](../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md) and [code-quality.md §0](../../docs/architecture/code-quality.md).
**Anti-goal:** closing a milestone/issue without a runtime path. Green unit tests alone are not done.

### Architecture DoD checklist (before status: done)
1. **Runtime path** — production caller + gate exist (not schema-only / pure-only)
2. **Config wired** — every new yml/env/L1 field is read by resolve/runtime
3. **Fail paths tested** — gate-off, reject, missing evidence, security rejects as applicable
4. **Security seams** — path allowlist/size, tenant/token, event redaction when relevant
5. **No fake compat** — no wrappers whose only job is avoiding the real call site
6. **Planner honesty** — task blockers empty; milestone claim matches code reality

### ACDD gate (new features / product flows)

If the task was **new behavior** or a **logical flow change** (not a one-line bugfix / pure rename / docs-only):

1. **Skill/workflow used** — `acdd-feature-development` / `/acdd` (or explicit waiver in the task journal)
2. **Coverage analysis** — exists / gap / reuse-vs-new recorded (task or agent-run)
3. **Golden scenario** — success + gate-off/fail-closed named
4. **Surfaces** — gRPC/CLI listed; **MCP only if a real consumer** needs it
5. **Human/operator notes** — enough to use the feature without reverse-engineering

Do **not** mark planner `status: done` if ACDD sections are empty while the task claims a product capability.

Authority: [TASK_DEFINITION_OF_DONE.md](../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md) §2 + §4 ACDD; template [TASK_ACDD_TEMPLATE.md](../../../planner/roadmap/TASK_ACDD_TEMPLATE.md).

### Verification Checklist
1. **Tests pass** — `uv run pytest` for affected services (prefer `./scripts/hooks/pre-push` / skill `test-suite` for full gate)
2. **Linting clean** — `uv run ruff check .` shows no errors
3. **Typing** — if `packages/core` or boundary types touched: `uv run basedpyright packages/core/src --warnings`
4. **Contract boundaries** — if types/payloads/JSON seams touched: follow `/contract-boundaries` workflow and `contract-boundaries` skill
5. **Runtime regression guards** — if typing/security/interceptor/engine annotations touched (see [type-boundaries.md §8.1](../../docs/architecture/type-boundaries.md)):
   ```bash
   uv run pytest packages/core/tests/test_contract_boundaries.py packages/core/tests/test_security.py -q
   uv run --package contextunity-worker pytest services/worker/tests/test_engine_imports.py -q
   ```
6. **Diff review** — review the aggregate diff for consistency
7. **Architecture conformance** — `uv run pytest tests/test_architecture_conformance.py` if touching imports, protos, or parsing
8. **No regressions** — verify adjacent functionality still works (service start if applicable)
9. **Architecture DoD** — all items in the Architecture DoD checklist above pass
10. **ACDD gate** — all items in the ACDD gate above pass (or waiver documented)

### If verification fails
- Fix the issue immediately
- Re-verify
- Report completion only after green status is achieved

## 4. Autonomous Bug Fixing
When encountering errors during task execution:
1. **Read the full traceback** — don't guess from the first line
2. **Identify root cause** — ask "why does this happen?" at least twice to find the root cause, not the symptoms
3. **Check if it's a known pattern** — search `rules/`, workflows, and KI summaries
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
- `# TODO: fix this later` without recording in the active `.agents/agent-run.md` tracking list
- `try: ... except: pass`
- Monkey-patching
- Duplicating code instead of refactoring

## 6. Regression Analysis (MANDATORY before large refactors)
Before any change touching **3+ files** or **core infrastructure**:
1. **Map dependencies** — which services/modules depend on the code being changed
2. **Identify test coverage** — verify there are tests for the affected paths
3. **Assess blast radius** — rate: Low (1 service) / Medium (2-3 services) / High (4+ or proto changes)
4. **Plan rollback** — know what "undo" looks like before starting

### Proto changes are HIGH risk by default
Any change to `protos/` files affects downstream services. Run proto compilation and test conformances immediately.

### Known patterns after type-hardening refactors (2026-05)

`basedpyright` green does **not** imply runtime OK. Match symptoms to checks:

| Symptom | Likely cause | Verify |
|---------|--------------|--------|
| All RPCs `DENIED` / `no token` / `caller=anonymous` | gRPC metadata normalized with `list` only | `test_security.py` (`TestMetadataNormalization`, tuple/`grpc.aio.Metadata`) |
| Worker exit 1: `NameError: RedisHuey` (or other `TYPE_CHECKING` symbol) | Runtime-evaluated annotations without `from __future__ import annotations` | `services/worker/tests/test_engine_imports.py` |
| Router graph: `PydanticUserError` / `define JsonValue` on `ModelRequest` | Plain recursive `TypeAlias` for `JsonValue` | `test_contract_boundaries.py`; keep PEP 695 `type JsonValue` in `core/types.py` |
| Bootstrap Shield sync fails with auth errors | Same as metadata row — often platform-wide | Re-run §8.1 runtime guard pytest block |

## 7. Task Progress Documentation
After every significant step:
1. **Update** `.agents/agent-run.md` with completed checkboxes
2. **Brief summary** to the user — what was done, what's next
3. If switching between sub-tasks, **state the context switch explicitly**

## 8. Service Start Verification
When working on service-level changes, verify the service starts:
```bash
# Standard start pattern for all services
cd services/<name>
uv run python -m <name>
```
If the service fails to start after your changes, treat this as a blocking issue and fix it before proceeding.
