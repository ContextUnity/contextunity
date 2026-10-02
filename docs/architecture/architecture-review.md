---
title: "Architecture Review"
doc_type: architecture
---

# Architecture Review

Use this review for control-plane, persistence, async lifecycle, shared
contracts, and structural refactors. It supplements the approved architecture
plan; it does not select new architecture.

## Review Closure

1. Trace the production caller, runtime gate, contract owner, consumer,
   authority, rollback, and observable result.
2. Trace contract propagation from producer through serialization, transport,
   validation, storage, read/render, and negative compatibility.
3. Inventory lifecycle and alternate paths: direct writes, imports, exports,
   cache, spool, retry, replay, migration, and fallback.
4. Classify every affected caller, schema, backend, and document as changed,
   proven unchanged, linked defer, or justified not applicable.
5. For durable state, verify one canonical validated aggregate and authorization
   predicate across every writer, then prove committed readback and cleanup.

## Structural Refactors

### Preserve behavior and public surface

When splitting an existing Python module, preserve bodies, signatures,
decorators, docstrings, constants, comments, exceptions, and public imports.
Use the repository-owned verifier and collect moved tests before conformance:

```bash
python scripts/verify_split_parity.py --before HEAD --source path/to/large.py --target path/to/new_package
pytest --collect-only <moved-test-scope>
uv run pytest tests/test_architecture_conformance.py -q
```
