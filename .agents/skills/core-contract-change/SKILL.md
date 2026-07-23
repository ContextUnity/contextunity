---
name: core-contract-change
description: "Use this skill to modify files in packages/core, update configuration schemas, register exceptions, and run core test suites."
---

# Core Contract Change Skill (Procedural Workflow)

Use this skill when editing files in `packages/core` or modifying global config/exception registries. Refer to the invariants defined in [core-contracts.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/core-contracts.md) and [type-boundaries.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/type-boundaries.md).

## Steps

0. **Pre-code evidence gate (Mandatory):**
   - Before a Core source, test, SDK, config, or proto edit, complete the gate in
     [`contextunity-acdd` evidence routing](../contextunity-acdd/references/evidence-routing.md):
     Code Map, ready Forge `_doc` documentation slice, verified Planner
     MemPalace rationale, ast-grep, and live-source reconciliation.
   - If these sources disagree, stop and run the scoped refresh/reinjection guard
     before changing the Core contract. Load
     [`working-memory`](../working-memory/SKILL.md) if a prior Core decision,
     incident, or migration constraint may change this contract.

1. **Contract boundaries (mandatory)**:
   - Read [`contextunity-acdd` contract boundaries](../contextunity-acdd/references/contract-boundaries.md) for every type, payload, parser, config, or SDK-client change.

2. **Locate & Edit Contracts**:
   - Locate the target models, configuration definitions, or exception classes within `packages/core/src/contextunity/core/` (e.g. `exceptions.py`, `config.py`, `tokens.py`).
   - Implement your changes, ensuring custom exceptions inherit from `ContextUnityError` and configurations are central.

3. **Run Core Tests**:
   - Run the dedicated core package unit tests:
     ```bash
     uv run pytest packages/core/tests/
     ```
   - If `types.py`, `security/interceptors.py`, or recursive aliases changed, also run
     [type-boundaries.md §8.1](../../../docs/architecture/type-boundaries.md) runtime guards:
     ```bash
     uv run pytest packages/core/tests/test_contract_boundaries.py packages/core/tests/test_security.py -q
     ```

4. **Verify gRPC Protos**:
   - If the changes impact protobuf definitions or `ContextUnit` serialization, run the compilation skill (`proto-change`).

5. **Verify Conformance**:
   - Ensure the monorepo constraints are fully preserved:
     ```bash
     uv run pytest tests/test_architecture_conformance.py
     ```

6. **Refresh Generated API Reference**:
   - If core public contracts, signatures, exceptions, or docstrings changed, run:
     ```bash
     python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py
     ```
