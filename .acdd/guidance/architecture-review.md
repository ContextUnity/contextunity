# Architecture review (ContextUnity)

**Leading word:** boundary layer. Use for architecture/control-plane,
persistence, async lifecycle, shared contracts, module boundaries, or structural
refactors. Detailed standards:
`docs/architecture/code-quality.md`, `platform-boundary.md`, and
`type-boundaries.md`.

The Planner ACDD template is the sole owner of matrix columns. This reference
explains how to complete them.

## Analyze the full architecture closure

1. **Production slice** — identify resolver, runtime caller, gate/default,
   contract owner, consumer, failure/rollback boundary, and observable result.
2. **Contract propagation** — trace producer → canonical owner → serializer →
   transport → strict validator → storage/export → read/render → negative
   compatibility. A Core type does not update a service validator implicitly.
3. **Authority and identity** — distinguish accounting from authorization;
   define required tenant/run/graph/node/attempt scope; reject cross-scope
   evidence; use distinct typed identities or an explicit tagged/composite
   result when domain meanings differ.
4. **Lifecycle and alternate paths** — identify state creator, task/context,
   mutator, propagation, consumer, and cleanup. Inventory direct writes,
   import/export, cache, spool, fallback, retry, replay, migration, and legacy
   paths.
5. **Aggregate and references** — enforce root/nested lineage, reference subsets,
   totals, outcomes, version closure, canonical bounded values, and reference
   resolution against the active registry/graph.
6. **Policy propagation** — trace every control and remaining-budget field to
   each required terminal consumer.
7. **Compatibility** — classify every caller/schema/backend as `change`,
   `prove unchanged`, `linked defer`, or justified `N/A`; unresolved decisions
   block design/contract. A domain status named `unknown` remains valid.
8. **Structural scope** — build matrix owner and review paths from the union of
   declared contract paths, Code Map `explain` ownership/boundaries, profiled
   `impact`, ranked `path`, changed-set `diff-impact`, and live ast-grep matches.
   Inspect and classify every additional path as `change`, `prove unchanged`,
   `linked defer`, or justified `N/A`.

Every persistence path must construct the same canonical validated aggregate
before a backend write. Partial nested validation is not equivalent.

## Proof

Add applicable adversarial tests before broad suites:

- cross-node/cross-attempt evidence isolation;
- success cannot replay completed work;
- root/nested mismatch and missing-reference rejection;
- live/direct/import write validation parity;
- task/context creation, propagation, and cleanup;
- direct/spool/cache/fallback identity parity;
- bounded evidence values and complete policy/budget round-trip;
- legacy schema/caller compatibility.

Build local and multi-model review scope from every `change` and
`prove unchanged` owner, not only the diff. Load the structured prompt from
[review.md](review.md) only after the intended diff and gates stabilize.

## Structural refactors

For files over 400 lines, separate behavior-preserving decomposition from
behavior changes. Preserve bodies, signatures, decorators, docstrings,
constants, comments, and exceptions. Verify parity:

```bash
python .acdd/scripts/verify_split_parity.py \
  --before HEAD --source path/to/large.py --target path/to/new_package
pytest --collect-only <moved-test-scope>
uv run pytest tests/test_architecture_conformance.py -q
```

## Done

All applicable matrix cells have an owner and proof; boundaries and conformance
hold; no critical unknown or alternate-path bypass remains.

## Durable-state closure extension

For durable state, async execution, storage, SQL/schema, or RLS scope, record
and prove this complete runtime chain before Build:

```text
production caller → runner → state snapshot → extractor
→ transaction → readback → cleanup
```

Name the owner, identity/tenant/run/attempt scope, failure/rollback behavior,
and observable proof at every arrow. The transaction must establish the same
canonical validated aggregate and authorization predicate used by every other
writer. Readback must prove the committed state under the intended principal;
cleanup must prove reset/deletion on success, failure, retry, and cancellation.

Run an ast-grep/direct-writer scan before Contract and record every residual
backend writer, import/export, migration, replay, fixture, cache, spool, and
fallback path. Each residual needs a receipt: `change`, `prove unchanged`,
linked `defer`, or justified `N/A`, plus owner and proof ID. No unreceipted
direct writer is admissible.

Durable/Postgres/RLS claims require the live lane:

```bash
env CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push
```

The receipt must show live PostgreSQL execution, the intended RLS principal,
allowed same-scope read/write, rejected cross-scope access, transaction
rollback behavior, committed readback, and cleanup. SQLite, mocked storage, or
an inner pytest pass cannot substitute for this evidence.
