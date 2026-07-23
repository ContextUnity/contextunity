# Test failure recovery (ContextUnity)

**Leading word:** root cause. Load after any required test failure, intermittent
failure, suite-order disagreement, unsupported runtime warning, or nonzero test
hook/gate exit. generic plugin `diagnose` owns the generic evidence → hypothesis → reproduce
→ fix loop; this reference owns repository-pattern discovery, test-harness repair,
and the nondeterminism barrier.

## 1. Invalidate green immediately

- Return an already-closed task/phase to `in_progress` or `blocked` before editing.
- Supersede the prior receipt. Contradictory evidence outranks an earlier pass.
- Use the outer hook/gate exit code. An inner `pytest passed` line cannot make a
  nonzero command green.
- Treat `_queue.Empty`, unhandled task/thread exceptions, gRPC/fork warnings,
  process leaks, order dependence, and untyped timeouts as failures, not noise.

## 2. Read the complete failure boundary

1. Preserve the full traceback, captured stderr, seed, command, suite position,
   timeout, process exit code, and warning lines.
2. Read the raising line, direct caller, fixture/process lifecycle, and cleanup.
3. Classify one owner before changing code:
   - product behavior or lifecycle;
   - test harness/fixture/import boundary;
   - generated/dependency mismatch;
   - external infrastructure with an independently reproduced cause.
4. Form one falsifiable root-cause hypothesis. Do not start with a list of fixes.

## 3. Discover the repository pattern first

Before creating a helper, package marker, import shim, retry, timeout, fake
service, or new fixture abstraction:

1. search the same test tree for the failing API and lifecycle primitive;
2. search repository-wide for analogous multiprocessing, subprocess, async task,
   gRPC, queue, fixture-reset, and support-module patterns;
3. inspect the nearest `conftest.py`, pytest import mode, package boundaries, and
   existing `*_support.py` modules;
4. prefer the established boundary used by neighboring tests;
5. explain why each existing pattern is insufficient before introducing a new
   abstraction.

Do not add `__init__.py`, mutate `sys.path`, change pytest import mode, add a
package, or move test code into production merely to make a spawned child
importable. Do not hide a lifecycle race with a longer timeout, retry loop,
`xfail`, skip, warning filter, reduced test selection, or replacement fake.

Do not introduce `fakeredis`, an in-memory database, fake broker, fake clock,
mock transport, or fake service merely because the real owner test fails or is
hard to start. Before using one:

1. locate and reuse the repository's existing fixture/factory;
2. identify the exact operations and failure semantics exercised by the failing
   path;
3. verify support against the installed fake version, its authoritative contract,
   and existing repository parity tests; do not assume a generic capability gap;
4. prove the task claim is unit-local, not a live backend claim;
5. retain or add a real-owner parity/integration lane for behavior the task claims;
6. explain with evidence why the existing real fixture and existing fake are
   insufficient.

A fake-only pass cannot resolve a failure observed against the real owner. Never
change production defaults or dependency selection so tests silently use a fake.

For process tests, prefer an existing subprocess/process-support boundary that
starts a clean interpreter and communicates through the real serialized
transport. Never `fork` a parent with active gRPC/background threads.

## 4. Reproduce the claimed cause

- Run the narrow test alone several times.
- Keep one stable affected-file/suite list while diagnosing; do not repeatedly
  rebuild broad commands from a changing worktree.
- Reproduce it in the original suite/order context; isolated green does not
  disprove process-global or fixture-order failure.
- After timeout or suspected infrastructure failure, classify it before retrying.
  Repeat only after changing code, environment, timeout, or selection, and record
  the exact failing test and random seed.
- Change one variable that follows from the hypothesis and confirm the expected
  failure difference before implementing the fix.
- If the proposed mechanism introduces a new failure, revert that attempt before
  trying another. Three failed mechanisms require escalation with evidence.

## 5. Fix the owning boundary

- Product defect → fix production ownership and add the narrow regression.
- Fixture/lifecycle defect → repair setup, isolation, cleanup, or process
  transport locally; preserve the production contract.
- Import/worker defect → use an existing importable support or subprocess script,
  not a repository-wide package-topology change.
- Infrastructure defect → retain a typed blocker unless the external cause is
  independently reproduced and corrected.

## 6. Nondeterminism barrier

After any intermittent concurrency, multiprocessing, subprocess, process-global,
or suite-order failure:

1. run the narrow reproduction at least 20 consecutive times in fresh processes;
2. run the original affected suite/order context;
3. run the exact task-appropriate gate twice consecutively with unchanged `HEAD`,
   diff hash, dependencies, generated inputs, and environment;
4. record both exits, seeds, durations, warnings, and stress counts.

Any recurrence, unsupported-runtime warning, changed diff, required skip, hook-
modified file, or nonzero outer exit resets the consecutive-green count.

## 7. Return to closure

Only after this procedure is green, return to [testing/release.md](testing/release.md)
for the structured receipt and [handoff.md](handoff.md) for status changes. One
lucky pass never restores a completion claim.
