---
name: core-contract-change
description: "Use this skill to modify files in packages/core, update configuration schemas, register exceptions, and run core test suites."
---

# Core Contract Change Skill (Procedural Workflow)

Use this skill when editing files in `packages/core` or modifying global config/exception registries. Refer to the invariants defined in [core-contracts.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/core-contracts.md).

## Steps

1. **Locate & Edit Contracts**:
   - Locate the target models, configuration definitions, or exception classes within `packages/core/src/contextunity/core/` (e.g. `exceptions.py`, `config.py`, `tokens.py`).
   - Implement your changes, ensuring custom exceptions inherit from `ContextUnityError` and configurations are central.

2. **Run Core Tests**:
   - Run the dedicated core package unit tests:
     ```bash
     uv run pytest packages/core/tests/
     ```

3. **Verify gRPC Protos**:
   - If the changes impact protobuf definitions or `ContextUnit` serialization, run the compilation skill (`proto-change`).

4. **Verify Conformance**:
   - Ensure the monorepo constraints are fully preserved:
     ```bash
     uv run pytest tests/test_architecture_conformance.py
     ```
