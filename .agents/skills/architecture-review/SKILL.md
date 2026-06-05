---
name: architecture-review
description: "Use this skill to analyze modularity, directory boundaries, imports, and verify codebase structure using structural search and conformance suites."
---

# Architecture Review Skill (Procedural Workflow)

Use this skill when refactoring codebase structures, checking file scale, adding packages, or introducing dependencies. Refer to [code-quality.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/code-quality.md), [platform-boundary.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/platform-boundary.md), and [type-boundaries.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/type-boundaries.md).

If the refactor touches types, payloads, or JSON seams, use **`contract-boundaries`** as the primary skill first.

## Steps

1. **Verify Line Limits**:
   - Check the length of all modified or added files.
   - If any file exceeds 400 lines, decompose it into smaller files or a package.

2. **Run Structural Code Verification**:
   - Use `ast-grep` (`sg`) to locate any imports violating project boundaries:
     ```bash
     sg --pattern "import ...extensions..."
     sg --pattern "from ...extensions... import ..."
     ```
   - Check if registry decorators or configs follow the established structure.

3. **Validate Codebase Architecture**:
   - Run the conformance tests to ensure all boundaries remain intact:
     ```bash
     uv run pytest tests/test_architecture_conformance.py
     ```

4. **Post-Refactor Sync**:
   - If files were moved or deleted, invoke the `mempalace-files-changed` and `handoff` skills.
   - Run the [docstring-standardization](file:///home/oleksii/ContextUnity/contextunity/.agents/skills/docstring-standardization/SKILL.md) skill to ensure docstrings in refactored interfaces are updated and standardized.
