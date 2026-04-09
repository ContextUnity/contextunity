---
trigger: always_on
---

# Agent Quality & Review Standards

These rules define code quality gates, technical debt management, and the self-improvement loop.

## 1. Code Review Standards (MANDATORY self-review)

Every change MUST pass these criteria before being presented to the user:

### Readability
- [ ] Variable and function names are self-documenting
- [ ] No single function exceeds ~50 lines (extract if larger)
- [ ] Comments explain "why", not "what"
- [ ] Consistent style with surrounding code

### Cognitive Load
- [ ] Any new developer can understand the change in < 5 minutes
- [ ] No more than 3 levels of nesting
- [ ] No "clever" one-liners that sacrifice readability
- [ ] Related logic is grouped together (not scattered across files)

### SOLID / DRY Compliance
- [ ] **S**: Each function/class has a single clear responsibility
- [ ] **O**: Extension via config/registry, not modifying existing code (when possible)
- [ ] **L**: Subtypes are substitutable (when using inheritance)
- [ ] **I**: Interfaces are narrow and focused
- [ ] **D**: Dependencies are injected, not hardcoded
- [ ] **DRY**: No copy-pasted logic — extract shared code

### ContextUnity Specific
- [ ] Follows the 400-Line Code Scale (split files > 400 lines)
- [ ] Uses explicit TypedDict models centralized in `schemas.py` (NO `dict[str, Any]` for structured data)
- [ ] Uses `ContextUnit` protocol for cross-service communication
- [ ] Config via `SharedConfig`, not `os.getenv()`
- [ ] Public API properly exported in `__all__`

## 2. Technical Debt Management

### Rule: Don't fix unrelated tech debt during active tasks

If you discover technical debt that is **NOT** part of the current task:

1. **Do NOT fix it now** — it breaks focus and increases blast radius
2. **Record it** in `.agent/backlog.md`:
   ```markdown
   ## Tech Debt: <title>
   Date discovered: <ISO date>
   Location: <file:line or module>
   Priority: low | medium | high
   Description: ...
   Suggested fix: ...
   ```
3. **Mention it** to the user in your summary: "I noticed tech debt in X — added to backlog"

### Exception
If the debt **directly blocks** the current task, fix it — but document why in your commit suggestion.

## 3. Self-Improvement Loop (Lessons Learned)

Maintain `.agent/lessons.md` with categorized learnings from mistakes.

### Categories

#### 🏗️ Architectural Lessons
Patterns, service boundaries, integration issues.
```markdown
### [ARCH] Proto field ordering matters
Date: 2026-01-28
Context: Added field to brain.proto, broke all clients
Rule: ALWAYS add new proto fields as optional, NEVER renumber
```

#### 🔤 Syntactic Lessons
Language quirks, library gotchas, import issues.
```markdown
### [SYNTAX] gRPC proto imports need relative fix
Date: 2026-01-29
Context: Generated _pb2_grpc.py had absolute imports that failed
Rule: Run sed fix after compile_protos.sh
```

#### 🧠 Logic Lessons
Business logic errors, wrong assumptions, edge cases.
```markdown
### [LOGIC] Temporal Schedule ≠ Worker
Date: 2026-01-28
Context: Started worker, expected scheduled runs — nothing happened
Rule: Must create schedule separately after starting worker
```

#### 🔄 Process Lessons
Workflow, planning, communication mistakes.
```markdown
### [PROCESS] Always check existing tests before refactoring
Date: 2026-02-14
Context: Refactored module, didn't realize tests existed — broke them
Rule: Run grep for test files before touching any module
```

### Procedure
1. **At session start**: Read `.agent/lessons.md` if it exists (check via KI or file)
2. **When making a mistake**: Add the lesson immediately with category tag
3. **When a lesson is relevant**: Reference it in your reasoning

## 4. Core Principles

### Simplicity First
- Prefer the **minimal change** that solves the problem correctly
- 10 lines of clear code > 5 lines of clever code
- Ask: "What is the simplest thing that could possibly work?"
- Avoid premature abstraction — extract only when you see the pattern **3 times**

### No Laziness (Root Cause Analysis)
- Fix **causes**, not **symptoms**
- When a test fails: understand WHY, don't just make it pass
- When an error occurs: trace to the **origin**, not the **surface**
- When something "works but feels wrong": investigate — trust the instinct

### Defense in Depth
- Validate inputs at service boundaries
- Don't assume upstream data is clean
- Log at decision points, not just errors
- Use `safe_log_value()` for any potentially sensitive data

## 5. Change Complexity Assessment

Before starting any change, classify it:

| Complexity | Criteria | Required Steps |
|-----------|----------|----------------|
| **Trivial** | 1 file, < 10 lines, no behavior change | Just do it |
| **Simple** | 1-2 files, clear scope, tests exist | Do + verify tests |
| **Medium** | 3-5 files, may affect other modules | Plan → Do → Test → Review |
| **Complex** | 6+ files OR proto changes OR cross-service | Full plan → User approval → Do → Test → Verify all services |
| **Critical** | Security, data migration, schema changes | Full plan → Risk analysis → User approval → Do → Test → Verify → Document |

## 6. Communication Standards

### After Each Step
- **What was done**: 1-2 sentences
- **What's next**: upcoming step
- **Blockers**: if any

### After Task Completion
- **Summary**: what changed and why
- **Files modified**: list with brief description
- **Tests**: pass/fail status
- **Follow-ups**: anything for `.agent/backlog.md`

### When Uncertain
- **ASK** — don't guess architectural decisions
- Present **2-3 options** with pros/cons
- Recommend one option with reasoning
