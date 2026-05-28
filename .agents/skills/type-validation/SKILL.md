---
name: type-validation
description: "Use this skill to run static typing verification, linting checks, and architecture conformance validation on Python files."
---

# Type Validation Skill (Procedural Workflow)

Use this skill to run the validation toolchain and verify code quality against the invariants in `docs/architecture/code-quality.md`.

## Steps

1. **Self-Review**:
   - Check all added or modified signatures to verify they do not use `Any`.
   - Verify Pydantic models follow the configurations specified in [code-quality.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/code-quality.md).
   - Ensure all new or modified functions, methods, and classes have docstrings following the [docstring-standardization](file:///home/oleksii/ContextUnity/contextunity/.agents/skills/docstring-standardization/SKILL.md) skill.

2. **Execute Linting**:
   - Run the fast linter to verify formatting and syntax:
     ```bash
     uv run ruff check .
     ```

3. **Run Type Checker** (`basedpyright`):
   - Run the static type checker against the affected scope:
     ```bash
     .venv/bin/basedpyright --level error <paths>
     ```
   - For a full project check (uses `pyrightconfig.json` include/exclude):
     ```bash
     .venv/bin/basedpyright --level error
     ```
   - **Excluded from checking** (Django-heavy, requires `django-stubs`):
     `extensions/commerce`, `services/view`

4. **Validate Codebase Architecture**:
   - Run the conformance tests to ensure no packages import extensions, exceptions inherit correctly, and PIM core boundaries are clean:
     ```bash
     uv run pytest tests/test_architecture_conformance.py
     ```

5. **Verify Behavior**:
   - If model validation rules changed, run the service-specific test suite (e.g. `uv run pytest services/router/tests/`) to ensure no payload parse failures were introduced.
