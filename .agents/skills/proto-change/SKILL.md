---
name: proto-change
description: "Use this skill to compile and verify gRPC protobuf stub definitions in packages/core/protos/."
---

# Proto Change Skill (Procedural Workflow)

Use this skill immediately after modifying `.proto` files in the monorepo. Refer to the invariants in [contextunit-protocol.md](file:///home/oleksii/ContextUnity/contextunity/docs/architecture/contextunit-protocol.md).

## Steps

1. **Locate & Modify Protos**:
   - Locate the target `.proto` file in `packages/core/protos/`.
   - Implement your changes, keeping in mind tag compatibility.

2. **Compile Protobufs**:
   - Regenerate the Python stubs by running:
     ```bash
     cd packages/core && bash compile_protos.sh
     ```

3. **Verify Imports**:
   - Check that `*_pb2.py` and `*_pb2_grpc.py` stubs under `packages/core/src/contextunity/core/` have updated.
   - Confirm that the build script successfully rewrote the relative imports.

4. **Verify Behavior**:
   - Run the core test suite to verify gRPC serialization logic works:
     ```bash
     uv run pytest packages/core/tests/
     ```
