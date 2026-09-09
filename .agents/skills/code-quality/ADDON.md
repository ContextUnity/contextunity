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
- Apply ContextUnity Pydantic hardening for changed boundary models.
- No changed production-code file may exceed 400 physical lines. No changed
  test file may exceed 800 physical lines, with a 10% tolerance (880 lines).
  Split before the applicable limit at an existing behavior/authority seam into
  named owner modules. Do not use mechanical chunks, generic
  `helpers.py`/`utils.py`, wildcard re-exports, or a large private
  implementation dump behind a facade.
- Before review, enumerate the exact changed production and test paths and
  record each physical line count against these limits or an explicit current
  Contract override. Do not infer changed-set compliance from a broad
  architecture suite.
- Preserve stable imports and behavior when extracting modules. Add import and
  production-path regressions for consumer-crossing extractions.

## Verification Route

1. Run focused success and rejection proof.
2. Run Ruff, BasedPyright, and architecture conformance for affected scope.
3. Escalate to compositional, PATH T, live PostgreSQL, or release proof for
   storage, migration, RLS, transaction, config, process, or service topology.
4. Load `test-contract-seam` for independently authored contract seams and
   `test-suite-refactor` for test split/replacement/deduplication/removal.
