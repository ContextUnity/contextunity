# Exact release gate and receipt

Load only after the intended code/test/config/generated/dependency diff is stable.

## Exact repository gate

From `contextunity/`:

```bash
# Unit/inproc + commerce; does not prove live Postgres
./scripts/hooks/pre-push

# Storage repository, SQL/schema/RLS, persistence codec, durable import/export
# writes, transaction/idempotency, live DSN, or durable backend-parity claims
CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push
```

A pure Brain algorithm, ranking, handler, or payload-only change does not require
live Postgres unless it changes or claims a durable-storage boundary. Required
live tests skipped in live-required scope fail the gate. `pre-commit`, manually
assembled pytest commands, or commit/push are not substitutes for this script.

The exact gate process exit code is authoritative. An inner `pytest passed` line
cannot make a nonzero hook/gate green. If a hook formats, regenerates, or otherwise
changes files, stage/recompute the diff hash and rerun the exact gate; the earlier
receipt is stale.

Any required failure, intermittent result, process/thread warning, unhandled
background exception, timeout, or suite-order disagreement leaves the release
gate red. Stop release processing and follow
[test-failure-recovery.md](../test-failure-recovery.md). Return here only after
its nondeterminism barrier passes.

## Receipt reuse

A successful receipt is reusable while all inputs are unchanged: `HEAD`,
working-tree diff hash, command, relevant environment, dependency/lock state,
and generated inputs. Do not run pre-push for orientation, a no-op turn,
Planner/docs-only edits, review with no accepted code changes, or merely to
confirm an unchanged receipt. Rerun only after an input changes or after a
classified transient infrastructure failure whose cause was corrected.

## Structured receipt

Until the repository emits stable JSON/JUnit automatically, record:

- command and UTC timestamp;
- `HEAD` and working-tree diff hash;
- exit status and pass/fail/skip counts;
- required skipped test names;
- random seed and duration;
- artifact/log path.

A summary line alone is not a receipt.

| Claim | Required evidence |
|---|---|
| Unit green | Targeted/unit receipt only |
| PATH L green | Claimed local factories/CLI/Huey path |
| Durable storage/RLS green | Live-required gate; required tests not skipped |
| Unit/inproc push gate green | Default pre-push script exit 0 |
| Compose E2E green | Explicit E2E environment and full-mesh run |
