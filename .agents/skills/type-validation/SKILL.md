---
name: type-validation
description: "Use AFTER contract-boundaries design is applied — run ruff, basedpyright (--warnings for core), architecture conformance, and targeted pytest. Not a substitute for docs/architecture/type-boundaries.md."
---

# Type Validation Skill (Procedural Workflow)

**Prerequisite:** Apply `.agents/skills/contract-boundaries/SKILL.md` first for any typing or payload boundary change.

Use this skill to run the validation toolchain. Invariants: [type-boundaries.md](../../../docs/architecture/type-boundaries.md), [code-quality.md](../../../docs/architecture/code-quality.md).

## 0. Do not greenwash incomplete architecture

Passing ruff/pyright **does not** mean a milestone is done. Types on a pure helper with no runtime path still fail [TASK_DEFINITION_OF_DONE.md](../../../../planner/roadmap/TASK_DEFINITION_OF_DONE.md). After toolchain green, confirm:

- New public types/config models are **read** by resolve/runtime (not orphan schema)
- No `cast` / `Any` / `# type: ignore` used to force “done”
- Handoff does not claim feature complete based only on typecheck

## Steps

1. **Self-Review** (against [type-boundaries.md](../../../docs/architecture/type-boundaries.md)):
   - No `Any`, `cast`, or `# type: ignore` for boundary fixes.
   - L2 guards (`is_json_dict` / `is_json_value`) on config/manifest/JSON load paths.
   - SDK call sites use `ContextUnitPayload` / `JsonDict`, not bare `dict[str, object]`.
   - Bare `object` reads use `contextunity.core.narrowing` or `sdk.payload.get_*` per §4.5 — no service re-exports or inline `cast`.
   - Pydantic bundle fields use `WireValue`, not recursive `JsonValue`.
   - Docstrings on new/changed public APIs per `docstring-standardization` skill.

2. **Execute Linting**:
   ```bash
   uv run ruff check packages/core/src packages/core/tests
   ```

3. **Run Type Checker** (`basedpyright`) from monorepo root:

   ```bash
   uv run basedpyright --project pyrightconfig.json --warnings
   ```

   Optional stricter pass on core only: `uv run basedpyright packages/core/src --warnings`

   After changing `types/django/stubs/*`, re-run the full project command above.

4. **Validate Architecture**:
   ```bash
   uv run pytest tests/test_architecture_conformance.py
   ```
   Includes `TestJsonParsingBoundary` (json only in `parsing.py`).

5. **Verify Behavior**:
   ```bash
   uv run pytest packages/core/tests/ -q --tb=short
   ```

5b. **Runtime regression guards** (when scope touched `types.py`, interceptors, Pydantic+`StructDataValue`, or engine `TYPE_CHECKING` annotations — see [type-boundaries.md §8.1](../../../docs/architecture/type-boundaries.md)):
   ```bash
   uv run pytest packages/core/tests/test_contract_boundaries.py packages/core/tests/test_security.py -q
   uv run --package contextunity-worker pytest services/worker/tests/test_engine_imports.py -q
   ```
   Do not claim typing work complete if only `basedpyright` passed.

6. **Refresh API Index** (if public surface changed):
   ```bash
   python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
   ```
