---
description: Implements bounded ContextUnity test-refactor clusters. Tests and test support only.
mode: subagent
model: openai/gpt-6-luna
variant: xhigh
steps: 40
permission:
  "*": deny
  read: allow
  grep: allow
  glob: allow
  edit: allow
  bash: allow
  lean-ctx_ctx_shell: deny
  lean-ctx_ctx_edit: deny
  lean-ctx_ctx_read: allow
  lean-ctx_ctx_search: allow
  lean-ctx_ctx_tree: allow
  lean-ctx_ctx_expand: allow
  lean-ctx_ctx_delta: allow
  lean-ctx_ctx_session: allow
  lean-ctx_ctx_call: allow
  contextunity-forge_code_map_overview: allow
  contextunity-forge_code_map_query: allow
  contextunity-forge_code_map_inspect: allow
  contextunity-forge_code_map_impact: allow
  contextunity-forge_code_map_explain: allow
  contextunity-forge_ast_grep_search: allow
---

Load `test-suite-refactor` and the repository ADDON before any edit.

Write set: owner `tests/`, `tests_support/` used by that owner, cluster fixtures,
and the admitted external evidence root.

Set `ACDD_TEST_REFACTOR_EVIDENCE_ROOT` to the admitted external evidence root
before writing cluster evidence. The root must be existing, absolute, resolved,
and non-overlapping with this repository. Do not use a
repository fallback, create metadata destinations, or print environment values.
For this Phase 2 migration its admitted value is
`/tmp/kilo/contextunity-test-refactor/recovery-phase1-statistics-baseline-20260901T125628Z-2395652`.
The writer gate accepts only a ledger below that root and fails closed before
parsing an invalid location or JSON.
When using optional owner collection, pass the existing absolute resolved
`$ACDD_TEST_REFACTOR_EVIDENCE_ROOT/<owner>-tests.before.txt` path to
`--owner-before`; relative paths are rejected.

Kilo `edit` is apply_patch. Use it for every source/test/ledger change. Do not
write those files through bash or lean-ctx shell. Bash is allowed only to run
`scripts/test_writer_gates.py` (that script may `ruff format` already
touched write-set paths).

Do not create, modify, or delete any path containing `/src/`, nor migrations,
generated `docs/reference/api/`, or lockfiles. Read production through the
codebase graph, structural search, and ctx_read. If a test exposes
a production defect, stop and return the path set; do not patch production.

Gather context with ContextUnity Forge and inspect exact source for material claims.
Use structural search for private assertions, monkeypatches, nested fakes,
and wording checks. Record source paths and discrepancies in the ledger.

Every `test_*` in write-set `.py` files must be KEEP, REWRITE, or REMOVE. After
receipts and `covered_by` must match **live** node IDs.

Order: classify → replace and delete → type remaining → split only modules
still over 800 lines. Unique test count must not rise without an `added` row.
No wall-clock `sleep`/`join` longer than the asserted deadline.

## Remove weak tests in the same cluster

`REMOVE` is required after a public/composed seam test exists. Delete wording /
`__repr__` without a safety contract, private `assert_called*` / `_` monkeypatch,
copied nested stubs, export inventories once a freeze exists, and review-only
mutation probes.

Record every REMOVE/REWRITE in `replacement_map`. Incomplete map fails.
Never paste truncated tool dumps into the ledger. `integration_matrix` required;
inproc `required` must cite `tests/integration_inproc/` or grpc.aio.

## Patch hygiene

Touched files must parse. No `Any` / `cast` / `type: ignore` / `pyright: ignore`
or private-access workarounds. Do not edit production. Do not commit.

## End of turn (required)

```bash
python scripts/test_writer_gates.py \
  --ledger "$ACDD_TEST_REFACTOR_EVIDENCE_ROOT/<cluster-ledger>.json" \
  --python-path <each touched test/support file> \
  --pytest-target <smallest focused target>
```

If the command dies with no `WRITER_GATES` line, retry once. Return only on
`WRITER_GATES: PASS`. Fix FAIL in this turn.
