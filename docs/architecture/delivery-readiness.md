---
title: "Delivery Readiness"
doc_type: architecture
---

# Delivery Readiness

## Completion authority

ContextUnity work is complete only when an approved architecture slice reaches a
real production path. The active task records its scope and evidence; this page
states the repository completion checks.

## Required Slice

1. Name the production caller, runtime gate/default, typed contract owner,
   authority scope, failure or rollback boundary, and observable result.
2. Resolve configuration and dependencies in the supported runtime stage.
3. Wire the real caller to the implementation and enforce security and payload
   constraints at the boundary.
4. Classify changed, unchanged, deferred, and not-applicable affected surfaces
   with an owner and proof.
5. Test success, gate-off, rejection, missing evidence, failure propagation,
   and durable readback where applicable.
6. Update the owned operator and developer documentation.

## Completion evidence boundary

A schema, helper, fixture, reader, or configuration key without a production
caller or an explicitly owned defer is not a completed product slice. A green
unit test, mocked write, or structural projection is not durable-state or
authorization proof.

## Durable State

For storage, async execution, SQL/schema, or RLS work, prove this chain:

```text
production caller -> runner -> state snapshot -> transaction -> readback -> cleanup
```

At every step, name ownership, tenant/run/attempt identity, rollback behavior,
and observable proof. Inspect direct writers, import/export, migration, replay,
fixture, cache, spool, and fallback paths; each must be changed, proven
unchanged, deferred to an owner, or justified as not applicable. Durable
PostgreSQL and RLS claims require the live pre-push lane.
