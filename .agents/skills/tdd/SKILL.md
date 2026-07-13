---
name: tdd
description: "Use this skill to execute the Red-Green-Refactor loop and run targeted or full test suites. Full suite lane map (PATH L CLI vs Compose Postgres vs E2E) is in the test-suite skill."
---

# TDD & Test Refactoring Skill (Procedural Workflow)

Use this skill whenever you write or modify tests or application logic, or when running test gates as part of an implementation loop. Ensure test design conforms to the guidelines in [testing-standards.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/testing-standards.md).

**Lane map / pre-push topology / PATH L vs prod-like Postgres / Compose E2E:** read [test-suite](../test-suite/SKILL.md). That skill owns *how the suite is organized*; this skill owns *how you drive Red-Green-Refactor and verification during coding*.

## 0. Architecture DoD (tests alone ≠ done)

Happy-path unit green does **not** complete a roadmap task. See [TASK_DEFINITION_OF_DONE.md](../../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md).

Mandatory test coverage for policy/runtime features:

- Gate **off** (static/default behavior)
- Gate **on** success path
- Fail-closed: reject, budget, missing evidence, security deny, invalid config
- When claiming Brain/Synapse/workflow: at least one test that exercises the **production call path** (or documented contract boundary), not only a pure helper

Do not mark planner task `status: done` if only pure-function tests exist while the runtime caller is missing.

## Steps

1. **Red Phase (Write Failing Test)**
   - Identify the target behavior.
   - Write a unit (or contract / inproc) test exercising this behavior.
   - Run the test to confirm it fails:

     ```bash
     uv run --all-packages pytest <path_to_test_file> -q --tb=short
     ```

2. **Green Phase (Make Test Pass)**
   - Implement the minimal amount of code needed to make the test pass.
   - Run the test to verify it passes.

3. **Refactor Phase (Clean Up)**
   - Refactor the implementation and the test code for clarity, modularity, and line limits.
   - Standardize docstrings of all new or modified functions and classes using the [docstring-standardization](../docstring-standardization/SKILL.md) skill when applicable.
   - Confirm all tests remain green.

4. **Verify Behavior Suite**
   - Widen scope from fastest / most targeted to broader coverage:

     ```bash
     # 1. Recently changed / picked files (if available):
     uv run --all-packages pytest --picked -q --tb=short

     # 2. Service or package tests for the area you touched:
     uv run --all-packages pytest <service_or_package>/tests/ -q --tb=short

     # 3. Architecture conformance when boundaries/contracts changed:
     uv run --all-packages pytest tests/test_architecture_conformance.py -q --tb=short
     ```

5. **Full gate before handoff / push**
   - Run the monorepo full gate (unit/inproc + prod-like Compose Postgres + commerce):

     ```bash
     ./scripts/hooks/pre-push
     # equivalent:
     bash scripts/hooks/run-pytest-gate.sh
     ```

   - What that gate starts, how `BRAIN_TEST_DSN` is set, PATH L CLI vs Postgres vs E2E: **[test-suite](../test-suite/SKILL.md)**.
   - Do **not** claim “tests passed” if you only ran unit tests while live Postgres cases were skipped and the task required storage/RLS proof.
   - Offline unit-only (rare): `CU_REQUIRE_LIVE=0 bash scripts/hooks/run-pytest-gate.sh` — then state honestly that prod-like Postgres was not run.

## Targeted runs during Red/Green

```bash
uv run --all-packages pytest path/to/test_file.py -q --tb=short
```

If Compose Postgres is already up, root `conftest.py` auto-exports `BRAIN_TEST_DSN` so live-gated tests in that file run without a manual export ritual. Prefer the full gate (step 5) over inventing one-off DSN recipes.

## Hooks (when you touch quality gates)

| Hook | Role |
|------|------|
| pre-commit | ruff + basedpyright + staged pytest (live env prep via `lib-test-env.sh`) |
| pre-push | full gate via `run-pytest-gate.sh` |

Install once: `./scripts/install-hooks.sh`.
Details and env vars: [test-suite](../test-suite/SKILL.md) and `scripts/hooks/README.md`.

## Related skills

| Need | Skill |
|------|--------|
| Full suite lanes, PATH L CLI, Compose Postgres, E2E, pre-push procedure | **[test-suite](../test-suite/SKILL.md)** |
| Compose start/rebuild/logs, network pytest image | [docker-compose](../docker-compose/SKILL.md) |
| Lint/pyright after typing work | [type-validation](../type-validation/SKILL.md) |
