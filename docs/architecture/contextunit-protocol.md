# ContextUnit Protocol (THE GOLDEN RULE)

This document defines the ContextUnit protocol, which governs all structured payloads and messages transmitted between ContextUnity services.

## The Protocol Invariant
ALL gRPC interactions MUST use the Pydantic `ContextUnit` model.
**NEVER** construct `context_unit_pb2.ContextUnit` directly in production code.

Only two narrow exceptions are recognized:
1. Low-level serialization tests that verify protobuf compilation itself.
2. `ContextUnit.to_protobuf()` method itself (the implementation).

```python
# ❌ INCORRECT (Strictly Forbidden)
unit = context_unit_pb2.ContextUnit()
unit.payload.update({"key": "value"})

# ✅ CORRECT
from contextunity.core import ContextUnit, context_unit_pb2

unit = ContextUnit(
    payload={"key": "value"},
    provenance=["service:action"],  # Provenance is REQUIRED
)
# Convert to protobuf just before sending
pb = unit.to_protobuf(context_unit_pb2)
```

---

## Provenance Requirements
Every `ContextUnit` MUST have a `provenance` list. This is the "trace bullet" that tracks the unit's journey through the system.
- **Format**: `["service:layer:action"]` (e.g., `["router:dispatcher:search_tool"]`)
- **Inheritance**: When responding to a request, extend the parent's provenance if relevant.
- **Conformance**: `tests/test_contextunit_conformance.py` enforces provenance on ALL constructors.

---

## Golden Paths for Schema Mutations

### Adding a ContextUnit Field
1. Add field to `ContextUnit` Pydantic model in `sdk/context_unit.py`.
2. Update `context_unit.proto` if it needs to be serialized over gRPC.
3. Run `uv run scripts/build_protos.py`.
4. Add tests to verify round-trip serialization.

### Adding a gRPC Method
1. Update proto file (`protos/brain.proto`, etc.).
2. Run `uv run scripts/build_protos.py`.
3. **Notify downstream services** — they must implement the new method.
