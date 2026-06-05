---
name: diagnose
description: "Use this skill when resolving a bug, analyzing a traceback, or fixing a test failure to systematically reproduce, isolate, and fix issues without guessing."
---

# Diagnose Skill

Use this skill immediately when a bug, traceback, test failure, or regression is encountered.

## Preconditions
- Stop writing implementation code.
- Clear any assumptions or guesses.

## Execution Checklist

### 1. Evidence Gathering
- [ ] Read the full traceback. Identify the originating service/module.
- [ ] Read the repository map `docs/repo_map.txt` (if present) to trace class hierarchies, dependencies, and entrypoints.
- [ ] Inspect boundaries (gRPC payloads, `ContextToken` scopes, request metadata).
- [ ] If error follows a **typing refactor**, check [type-boundaries.md §8.1](../../../docs/architecture/type-boundaries.md) symptom table:
  - `no token` / `caller=anonymous` → gRPC metadata container shape (`tuple` vs `list`)
  - `NameError` for `RedisHuey` etc. → missing `from __future__ import annotations`
  - `PydanticUserError` / `define JsonValue` → `JsonValue` must be PEP 695 `type` alias in `core/types.py`
- [ ] Locate the exact file and line number where the exception is raised.
- [ ] Use `ast-grep` (`sg -p "..."`) to find all callers or references to the failing class, method, or decorator to verify global impact.

### 2. Hypothesis & Reproduction
- [ ] Form a single, concrete hypothesis explaining the root cause.
- [ ] Create a minimal reproduction (a targeted unit test or isolated CLI execution).
- [ ] Run the reproduction and confirm it fails in the expected manner.

### 3. Implement Fix & Verify
- [ ] Implement the minimal code change to resolve the root cause.
- [ ] Run the reproduction test to verify it passes.
- [ ] Run `uv run ruff check .` and `uv run pytest` to ensure no regressions.

### 4. Loop Protection
- [ ] Count failed attempts to fix this specific issue.
- [ ] **If >= 3 attempts fail**: Stop immediately. Escalate to the human partner with:
  1. The error details and traceback.
  2. The 3 attempted fixes and why they failed.
  3. Your current architectural hypothesis.

## Done Criteria
- Root cause is fixed and verified by a passing test.
- No regressions introduced (verified by full test suite).
- All changes tracked in `.agents/agent-run.md` (`changes` field).
