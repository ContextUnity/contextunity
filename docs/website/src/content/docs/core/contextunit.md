---
title: ContextUnit Protocol
description: The universal data contract (envelope) for all gRPC calls in ContextUnity.
---

**ContextUnit** is the universal data contract and payload envelope for all interactions across the ContextUnity ecosystem. Whether ContextRouter is speaking to ContextBrain, or an external system (like a Django app) is calling a ContextUnity service, the input and output must always be a `ContextUnit`.

## Protocol Definition

A `ContextUnit` is serialized using Protocol Buffers and carries data, provenance, security scopes, and tracing metadata:

```proto
message ContextUnit {
    string unit_id = 1;              // UUIDv4 (auto-generated)
    string trace_id = 2;             // UUIDv4 cross-service trace
    string parent_unit_id = 3;       // Optional parent reference
    Modality modality = 4;           // text/audio/spatial/image
    google.protobuf.Struct payload = 5;  // Domain-specific data
    repeated string provenance = 6;  // Data journey labels
    repeated CotStep chain_of_thought = 7;
    UnitMetrics metrics = 8;
    SecurityScopes security = 9;
    google.protobuf.Timestamp created_at = 10;
}
```

## Gold Standard Patterns

The ContextUnit protocol enforces strict guidelines across all components (enforced by the `tests/test_contextunit_conformance.py` compliance scanner).

### 1. Pydantic over Protobuf
Never construct raw Protobuf responses directly using `context_unit_pb2.ContextUnit()`. Always go through the Python Pydantic wrapper `ContextUnit`, and serialize it using `.to_protobuf()`.

**✅ Valid:**
```python
from contextcore import ContextUnit

unit = ContextUnit(
    payload={"status": "success"},
    provenance=["my_service:action"]
)
return unit.to_protobuf(pb2)
```

**❌ Invalid (Forbidden):**
```python
# Fails automated integration checks!
unit = context_unit_pb2.ContextUnit()
unit.payload.update({"status": "success"})
```

### 2. Mandatory Provenance
Every `ContextUnit()` constructor must include a `provenance=[...]` chain. Provenance is a linear history of where this data has traveled or how it was mutated. 

Whenever you receive a `ContextUnit` and pass it down another hop, you must **extend** the provenance without mutating the original:

```python
# Extending provenance safely
new_unit = ContextUnit(
    payload=new_data,
    provenance=list(parent_unit.provenance) + ["my_service:hop"]
)
```

### 3. Tracing Context (parent_unit_id)
When creating responses built from an incoming RPC request, standard practice demands inheriting the `trace_id` by passing the original parent.

```python
ContextUnit(
    payload=my_data,
    parent_unit_id=incoming_unit.unit_id,
    trace_id=incoming_unit.trace_id,
    provenance=list(incoming_unit.provenance) + ["service:response"]
)
```

### 4. Error Payloads
`ContextUnit` is strictly typed. Even within exception handlers or error paths, never return an empty `ContextUnit`. You must populate the `payload` with the error description and properly categorize the `provenance` (e.g., `zero:anonymize:error`).

## Enforced Conformance

As of February 2026, the entire architecture enforces a **100% ContextUnit Conformance**. Any deviation from these Gold Standard Patterns (such as payload mutation or raw constructor use) will instantly fail the CI/CD pipeline via the `test_contextunit_conformance` scanner.
