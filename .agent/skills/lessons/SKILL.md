---
name: Lessons & Self-Improvement
description: How to maintain and use the lessons.md self-improvement loop
---

# Lessons & Self-Improvement Skill

This skill describes how to maintain and leverage the categorized lessons system.

## File Location

`.agent/lessons.md` in the project root `.agent/` directory.

## Lesson Categories

Each lesson is tagged with a category for fast retrieval:

| Tag | Category | Examples |
|-----|----------|----------|
| `[ARCH]` | Architectural | Service boundaries, proto design, module structure |
| `[SYNTAX]` | Syntactic | Language quirks, library APIs, import patterns |
| `[LOGIC]` | Logic | Wrong assumptions, edge cases, business rules |
| `[PROCESS]` | Process | Planning mistakes, communication, workflow |
| `[SECURITY]` | Security | Token handling, PII leaks, config exposure |
| `[PERF]` | Performance | N+1 queries, memory leaks, slow operations |

## Lesson Format

```markdown
### [CATEGORY] Brief title
- **Date**: ISO date
- **Context**: What happened (1-2 sentences)
- **Root Cause**: Why it happened
- **Rule**: What to do differently (imperative statement)
- **Affected**: files/services/patterns impacted
```

## When to Write a Lesson

1. **After fixing a bug** that took > 1 attempt
2. **After a regression** — something that was working broke
3. **After a wrong assumption** — you expected X but got Y
4. **After user correction** — user pointed out a better approach
5. **After discovering an undocumented pattern** — something that should be in rules but isn't

## When to Read Lessons

1. **At session start** — scan for relevant categories
2. **Before touching a service** — filter by `[ARCH]` + service name
3. **When an error looks familiar** — search lessons before debugging from scratch
4. **Before refactoring** — check `[PROCESS]` lessons about past refactoring mistakes

## ContextUnity-Specific Lessons to Bootstrap

These are known gotchas from the project history:

### [ARCH] Proto fields are append-only
- **Rule**: NEVER remove or renumber proto fields. Add as `optional`.
- **Affected**: `services/contextcore/protos/`

### [SYNTAX] gRPC generated imports need fixing
- **Rule**: After `compile_protos.sh`, run sed to fix relative imports.
- **Affected**: `services/contextcore/src/contextcore/*_pb2_grpc.py`

### [LOGIC] Temporal Schedule ≠ Worker
- **Rule**: Starting a Worker does NOT create a Schedule. Must create schedule separately.
- **Affected**: Any Temporal-based project

### [LOGIC] ContextUnit uses `payload`, not `metadata`
- **Rule**: Data goes in `unit.payload`, not `unit.metadata`.
- **Affected**: All gRPC calls

### [ARCH] 400-Line Code Scale
- **Rule**: Any file > 400 lines MUST be split into a subpackage with focused modules.
- **Affected**: All services

### [PROCESS] Always check existing tests before refactoring
- **Rule**: `find_by_name` or `grep_search` for test files before modifying any module.
- **Affected**: All refactoring tasks

### [SECURITY] No os.getenv for managed settings
- **Rule**: Use `SharedConfig` / `SharedSecurityConfig`. Direct `os.getenv()` is forbidden.
- **Affected**: All services

### [ARCH] Service AGENTS.md takes precedence for service-specific context
- **Rule**: Check `services/<name>/AGENTS.md` before operating on a service.
- **Affected**: All services
