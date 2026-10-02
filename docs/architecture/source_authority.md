---
title: "Runtime and Documentation Authority"
doc_type: architecture
---

# Runtime and Documentation Authority

This document defines which source owns runtime truth and
documentation in the ContextUnity monorepository.

## Runtime behavior

> [!IMPORTANT]
> Invariant: Live source code, contracts, configuration, and active tests define current runtime behavior, types, commands, and interfaces.

Use `packages/`, `services/`, and `extensions/` to verify implementation.
Use `packages/core/protos/` and owning schemas for wire contracts. Use `tests/`
to verify observable behavior and failure handling. A prose target or roadmap
does not override those runtime facts.

When documentation conflicts with source, update the documentation to match
the current implementation or label unimplemented behavior as planned. When a
wire contract and its implementation disagree, report the mismatch to the
contract owner; do not treat either side as proof that the other is current.

## Documentation state

`docs/` describes current architecture, runtime contracts, and operator
procedures. Generated context dumps are derived output.
Historical audit and handoff records retain their stated date and status.

## Conflict resolution

1. Verify runtime claims against live implementation, contracts, configuration,
   and active tests.
2. Update stale documentation at its owning page and preserve explicit planned
   or historical status where applicable.
3. Route disagreements between implementation and public contracts to their
   owning maintainers; do not resolve them by promoting a prose document.

See [documentation overview](../README.md),
[canonical vocabulary](../naming/canonical_vocabulary.md), and
[ContextUnity code quality](code-quality.md).
