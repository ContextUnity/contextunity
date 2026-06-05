---
name: acdd-feature-development
description: "Use this skill to execute the 5-step Agentic Contract-Driven Development loop: Golden Scenario, Contract, Interface, Implementation, and TDD."
---

# ACDD Feature Development Skill (Procedural Workflow)

Use this skill whenever you start building a new feature or altering a logical flow in ContextUnity.

## Steps

1. **Locate & Orient**:
   - Locate the target directories and entrypoints using the workspace repository map at `docs/repo_map.txt`.

2. **Step 1: Golden Scenario**:
   - Write down or formulate an end-to-end success path (e.g., a CLI output or an integration test case).
   - Document the expected inputs and outputs.

3. **Step 2: Contract Definition**:
   - Define type signatures, constraints, and exceptions following [code-quality.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/code-quality.md).
   - Ensure exceptions map to the guidelines in [core-contracts.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/core-contracts.md).

4. **Step 3: Interface Design**:
   - Draft the calling interface: gRPC method, CLI subcommand, or API routes.
   - Keep interface signatures logic-agnostic.

5. **Step 4: TDD Implementation**:
   - Implement the feature using the `tdd` skill.
   - Run the validation and conformance test suite:
     ```bash
     uv run ruff check .
     uv run pytest tests/test_architecture_conformance.py
     ```

6. **Step 5: Document and Sync**:
   - Ensure all public functions, classes, and methods have Google-style docstrings conforming to the [docstring-standardization](file:///home/oleksii/ContextUnity/contextunity/.agents/skills/docstring-standardization/SKILL.md) skill.
   - Update `step` and `changes` in `.agents/agent-run.md`.
   - Regenerate the repository map:
     ```bash
     python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
     ```
