# ContextUnit Protocol Conformance Audit

## Status: Active

## The Rule

**ALL gRPC interactions MUST use Pydantic ContextUnit — NEVER raw protobuf constructors.**

## Correct Pattern

```python
from contextunity.core import ContextUnit, context_unit_pb2

# ✅ Construct via Pydantic
unit = ContextUnit(
    payload={"key": "value"},
    provenance=["service:action"],
)

# ✅ Serialize for gRPC
pb = unit.to_protobuf(context_unit_pb2)

# ✅ Parse gRPC response
unit = ContextUnit.from_protobuf(response)
```

## FORBIDDEN (Anti-Pattern)

```python
# ❌ Raw protobuf constructor
pb = context_unit_pb2.ContextUnit(payload=...)

# ❌ Direct protobuf mutation
unit.payload.update({...})
unit.security.read.append("scope")

# ❌ Raw protobuf parsing
data = MessageToDict(resp.payload)
```

## Why

1. **Type safety** — Pydantic validates all fields at construction time
2. **Provenance tracking** — every unit gets a data journey label
3. **Security scopes** — enforced via SecurityScopes model
4. **Consistency** — one way to create, serialize, and parse units

## Enforcement

- Static analysis test: `tests/test_contextunit_conformance.py`
- Pre-push hooks check for violations
- CI pipeline runs conformance tests on every service change

## Exceptions

Only two narrow exceptions are recognized:

1. **Proto compilation tests** — files that verify protobuf field existence (listed in `ALLOWED_RAW_PB2_FILES`)
2. **`.to_protobuf()` calls** — the only correct way to produce pb2 objects from Pydantic ContextUnit
