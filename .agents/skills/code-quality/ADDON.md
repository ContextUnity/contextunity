# ContextUnity Code-Quality Add-On

Load this add-on after the global `code-quality` skill. It routes to canonical
ContextUnity authority and does not duplicate it.

## Read First

1. Read [code quality](../../../docs/architecture/code-quality.md).
2. Read [type boundaries](../../../docs/architecture/type-boundaries.md) for
   payload, parser, or typed-domain changes.
3. Read [`TESTS.md`](../../../TESTS.md) before selecting proof.
4. Read the owning package/service `AGENTS.md` for narrower rules.

## ContextUnity Requirements

- Apply the zero-`Any`, strong SDK return, canonical type, and narrowing rules
  from code quality and type boundaries. Use `contextunity.core.types`,
  `contextunity.core.sdk.types`, `contextunity.core.narrowing`, and
  `contextunity.core.sdk.payload` at their owned boundaries.
- Prioritize architectural cohesion: keep a unified workflow, domain service, or
  data model in one clear, readable file whenever sequential reading improves comprehension.
- Split modules along real architectural seams: distinct public/RPC ingress,
  core domain logic, and database persistence layers.
- Evaluate modularity based on logic correctness, testability, and cohesion rather
  than line-count metrics.
- Preserve stable imports and behavior when extracting modules. Add import and
  production-path regressions for consumer-crossing extractions.

## Verification Route

1. Run focused success and rejection proof.
2. Run Ruff, BasedPyright, and architecture conformance for affected scope.
3. Escalate to compositional, PATH T, live PostgreSQL, or release proof for
   storage, migration, RLS, transaction, config, process, or service topology.
4. Load `test-contract-seam` for independently authored contract seams and
   `test-suite-refactor` for test split/replacement/deduplication/removal.
