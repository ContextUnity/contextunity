# Review (ContextUnity)

Load only after the intended diff and required pre-review gates are stable.
Review never substitutes for runtime, negative, parity, or exact-gate evidence.

Compatibility copy. Canonical launch is [`.acdd/guidance/review.md`](../../../.acdd/guidance/review.md).

## Launch

The `acdd-flow` coordinator launches the adapter's final-review roles natively
in Kilo.

## Scope

Generate `SCOPE` as the deterministic union of:

- changed code/test/config/generated/dependency paths;
- every matrix `change` and `prove unchanged` owner;
- canonical types, serializers/transports, strict validators, storage codecs and
  direct writes;
- import/export/cache/spool/fallback/retry/replay/migration paths;
- lifecycle owners, legacy callers/schema versions, projections, and negative
  tests.

## Local adversarial review

Before multi-model review:

1. Run `ctx_review(action="diff-review", path=<current git diff>, depth=3)`.
2. Run `ctx_callgraph(action="risk", depth<=3)` for each changed public or
   boundary symbol.
3. Inspect every reported caller and candidate finding in live source. Add
   relevant callers, validators, persistence/config owners, and negative tests
   to `SCOPE`.

Use lean-ctx results to choose what to inspect. Report a finding only when live
source proves an exact location, reachable failure scenario, root cause, owning
boundary, and required regression test.

Then run a local `/skill:code-review diff` (or equivalent) before the adapter
host launch. Request Changes for every actionable correctness or security gap.

```text
Review SCOPE.

Pass 1 — security and authority
- authorization versus accounting evidence;
- tenant/run/graph/node/attempt isolation and cross-scope rejection;
- raw content, PII, secrets, referential integrity, and fail-closed behavior.

Pass 2 — legacy and identity
- existing callers, schema versions, import/export, and compatibility behavior;
- direct/fallback/spool/cache identity and return-contract parity;
- primitive IDs whose meaning changes by path.

Pass 3 — architecture
- canonical aggregate validation before every write;
- state ownership across request/task/context creation, propagation, and cleanup;
- root/nested aggregate closure and policy/budget propagation;
- validation parity across direct write, import/export, cache, spool, fallback,
  retry, replay, migration, and legacy paths.

Do not treat green tests or typing as proof. For each finding report exact
file:line evidence, failure/exploit scenario, root cause, owning boundary,
required regression test, and verdict.
```

Fix accepted findings at the owning boundary, run their narrow regressions, and
rerun every invalidated gate receipt.

## Complete code review

After source, tests, configuration, generated artifacts, and release proofs
settle, run **Launch** above. Message / `intent.text` must begin with
`CODE REVIEW ONLY` and include `SCOPE`. Follow the host lifecycle until
terminal; after accepted fixes and their regression gates, launch a **new**
independent review (new request JSON + new `acdd review` transcript id) on the
same scope — do not treat local green as a substitute.

Inline `review` evidence records the adapter, review session UUID, independent
provenance, terminal verdict, current input fingerprint, authority/caller/impact
coverage, bounded findings, dispositions, and residual blockers. Do not copy Pi
transcripts. The audit adapter publishes only a selected final code-review
report.

## Exit

Proceed to handoff only when no accepted, residual, or regression finding
remains and every finding-invalidated receipt is current.
