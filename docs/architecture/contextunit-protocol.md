---
title: "ContextUnit protocol"
doc_type: architecture
---

# ContextUnit protocol

## Envelope and provenance

`ContextUnit` is the canonical context envelope shared by service SDKs. Its
Pydantic model is
`packages/core/src/contextunity/core/sdk/contextunit.py`; its wire contract is
`packages/core/protos/contextunit.proto`.

The model carries identity, tenant scope, content, metadata, provenance, and
timestamps. `provenance` is always a list and defaults to an empty list. A
producer must add or extend provenance when a meaningful transformation or
cross-service boundary requires attribution; the model does not fabricate a
non-empty chain for raw local construction.

## Boundary rule

> [!IMPORTANT]
> Invariant: Protobuf messages cross into typed SDK/domain models only at an
> explicit adapter boundary; domain code does not rely on implicit conversion.

Application code uses the Pydantic model. gRPC adapters convert explicitly at
the wire boundary with `to_protobuf` and `from_protobuf`. Do not pass protobuf
messages through domain code or rely on implicit conversion.

Tests must cover round-trip conversion, tenant preservation, metadata and
timestamp fidelity, empty provenance, and extended provenance.

## Regenerating protobuf code

From the repository root:

```bash
cd packages/core
./compile_protos.sh
```

The script compiles all core protobufs, fixes generated package imports, and
formats the generated modules. Commit contract and generated stub changes
together.
