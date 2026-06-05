---
name: core-contract-change
description: "Use this skill to modify files in packages/core, update configuration schemas, register exceptions, and run core test suites."
---

# Core Contract Change Skill (Procedural Workflow)

Use this skill when editing files in `packages/core` or modifying global config/exception registries. Refer to the invariants defined in [core-contracts.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/core-contracts.md) and [type-boundaries.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/type-boundaries.md).

## Steps

0. **Contract Boundaries (Mandatory)**:
   - Read and follow `.agents/skills/contract-boundaries/SKILL.md` for any type, payload, parsing, or SDK client change.

1. **Locate & Edit Contracts**:
   - Locate the target models, configuration definitions, or exception classes within `packages/core/src/contextunity/core/` (e.g. `exceptions.py`, `config.py`, `tokens.py`).
   - Implement your changes, ensuring custom exceptions inherit from `ContextUnityError` and configurations are central.

2. **Run Core Tests**:
   - Run the dedicated core package unit tests:
     ```bash
     uv run pytest packages/core/tests/
     ```
   - If `types.py`, `security/interceptors.py`, or recursive aliases changed, also run
     [type-boundaries.md §8.1](../../../docs/architecture/type-boundaries.md) runtime guards:
     ```bash
     uv run pytest packages/core/tests/test_contract_boundaries.py packages/core/tests/test_security.py -q
     ```

3. **Verify gRPC Protos**:
   - If the changes impact protobuf definitions or `ContextUnit` serialization, run the compilation skill (`proto-change`).

4. **Verify Conformance**:
   - Ensure the monorepo constraints are fully preserved:
     ```bash
     uv run pytest tests/test_architecture_conformance.py
     ```

5. **Refresh Generated API Reference**:
   - If core public contracts, signatures, exceptions, or docstrings changed, run:
     ```bash
     python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
     ```
