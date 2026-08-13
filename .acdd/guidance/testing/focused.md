# Focused and component gates

Load when running the narrowest existing proof, authoring an admitted late
contract-seam test, or widening through the changed component.

## Stabilization ladder

1. Run one deterministic test for the owning seam. During Build this must already
   exist; under `deferred-final-test`, new authoring occurs only through
   `test-contract-seam` after implementation review convergence.
2. Run the changed test module.
3. Run the smallest cross-boundary contract test when applicable.
4. Run affected component suites.
5. Run Ruff and BasedPyright for the affected scope.
6. Move to compositional or release routing only after these pass.

If any required test fails, times out, flakes, emits an unsupported runtime
warning, or disagrees by suite order, stop this ladder and follow
[../test-failure-recovery.md](../test-failure-recovery.md). Return here only after
the narrow reproduction passes under that procedure.

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest path/to/test_file.py -q --tb=line
# on fail only:
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest path/to/test_file.py --lf -q --tb=short
```

Do not use `-v`/`-vv`/`-s` on the ladder. Widen target only after the narrower
passes; never jump to the full monorepo for a first check.
