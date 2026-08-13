# Review (ContextUnity)

Load only after the intended candidate and required pre-review evidence are
stable. Review never substitutes for runtime, negative, parity, or exact-gate
evidence.

## Launch

The `acdd-flow` coordinator launches the adapter's final-review roles natively
in Kilo after the candidate is stable. The launch brief must begin with `CODE
REVIEW ONLY` and identify the frozen authority, candidate revision, accepted
claims, non-claims, deferred boundaries, and deterministic scope.

`acdd-kilo` owns only the independent Contract verifier. It does not launch
final reviewers or synthesis. The coordinator preserves the independent raw
structured reports, launches the native synthesizer role, and records every
resulting disposition. Do not substitute an audit adapter or copy a transcript
into evidence. A selected final report may be published under
`../audit/reviews/`; the owning repository's coordinator remains the admission
authority.

## Scope

Generate scope as the deterministic union of:

- changed code, tests, config, generated, and dependency paths;
- every matrix `change` and `prove unchanged` owner;
- canonical types, transports, validators, storage codecs, and direct writes;
- import/export/cache/spool/fallback/retry/replay/migration paths;
- lifecycle owners, legacy callers/schema versions, projections, and negative
  proofs.

## Dimensions

Review all applicable dimensions:

- authorization versus accounting evidence;
- tenant/run/graph/node/attempt isolation and cross-scope rejection;
- raw content, PII, secrets, referential integrity, and fail-closed behavior;
- existing callers, schema versions, import/export, and compatibility behavior;
- direct/fallback/spool/cache identity and return-contract parity;
- canonical aggregate validation before every write;
- state ownership across creation, propagation, effects, and cleanup;
- root/nested aggregate closure and policy/budget propagation;
- validation parity across direct, import/export, cache, spool, fallback, retry,
  replay, migration, and legacy paths.

Every finding requires exact source evidence, a reachable failure scenario,
root cause, owning boundary, and required proof. Green tests or typing alone are
not sufficient.

## Exit

Preserve malformed and minority output. Give every raw finding exactly one
disposition. Fix accepted findings at the owning boundary and invalidate only
intersecting evidence and dependent seams. Proceed to Handoff only when the
current review is terminal and no accepted, residual, malformed, or regression
finding remains.
