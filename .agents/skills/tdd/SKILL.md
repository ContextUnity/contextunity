---
name: tdd
description: "Use this skill to execute the Red-Green-Refactor loop and run targeted or full test suites."
---

# TDD & Test Refactoring Skill (Procedural Workflow)

Use this skill whenever you write or modify tests or application logic. Ensure test design conforms to the guidelines in [testing-standards.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/testing-standards.md).

## Steps

1. **Red Phase (Write Failing Test)**:
   - Identify the target behavior.
   - Write a unit test exercising this behavior.
   - Run the test to confirm it fails:
     ```bash
     uv run pytest <path_to_test_file>
     ```

2. **Green Phase (Make Test Pass)**:
   - Implement the minimal amount of code needed to make the test pass.
   - Run the test to verify it passes.

3. **Refactor Phase (Clean Up)**:
   - Refactor the implementation and the test code for clarity, modularity, and line limits.
   - Standardize docstrings of all new or modified functions and classes using the [docstring-standardization](file:///home/oleksii/ContextUnity/contextunity/.agents/skills/docstring-standardization/SKILL.md) skill.
   - Confirm all tests remain green.

4. **Verify Behavior Suite**:
   - Run tests starting from the fastest, most targeted scope to the full suite:
     ```bash
     # 1. Run only recently changed files:
     uv run pytest --picked

     # 2. Run the specific service tests:
     uv run pytest <service_dir>/tests/

     # 3. Verify architecture conformance:
     uv run pytest tests/test_architecture_conformance.py
     ```
