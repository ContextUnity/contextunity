# ContextUnity Contract-Seam Test Add-On

Load this add-on after global `test-contract-seam` for deferred final-test work
in the ContextUnity monorepo. It adds repository lanes and boundaries without
weakening global admission, independence, sensitivity, or evidence rules.

## Routes

1. Read the repository and owning package/service `AGENTS.md` files.
2. Read [`TESTS.md`](../../../TESTS.md), then
   select the focused, compositional, release, or failure-recovery procedure
   required by the approved contract seam.
3. Derive test and fixture writes from the approved architecture plan.
   Production, contract, migration, and documentation changes return to the
   delivery role.
4. Use the quiet focused command from repository `AGENTS.md`; widen only to the
   consumer/backend lanes named by the evidence map.

For `deferred-final-test`, the admitted pre-Build Contract must already freeze
the observable outcome, failure semantics, required lane, and sensitivity
mutation. Keep executable authoring after implementation review convergence so
tests cannot canonize an unsettled or defective implementation. The independent
test author uses implementation only to locate the public seam; expected results
come exclusively from the frozen authority.

## Evidence

- Prove the real SDK, gRPC, workflow, storage, CLI, or MCP seam claimed by the
  contract. Helper-only and source-text assertions remain supplemental.
- Cover gate-off, invalid scope/tenant/token, malformed payload, exact limits,
  durable readback, and backend parity when applicable.
- Run one named sensitivity break per accepted claim. A green suite without a
  detected deliberate break does not close coverage.
- Do not sync source, tests, fixtures, or evidence into MemPalace. Planner stores
  only task conclusions and immutable host evidence references.

## Lane Selection

| Claim | Required lane |
| --- | --- |
| Source, schema, generated API, config rendering | `tests/contracts/`, marker `contract` |
| gRPC, SDK, auth, or interceptor wiring | `tests/integration_inproc/`, marker `inproc`, real server and client |
| Cross-process or repository integration | `tests/integration/`, marker `integration`, real production boundaries |
| Owner-local service, storage, or workflow behavior | Owning package or service integration suite |
| Postgres, RLS, Redis, migration, filesystem, process, restart, or backend parity | Marker `integration_live` and repository live gate |

Never treat metadata setup or an in-memory payload assertion as integration
evidence. Put fakes behind the claimed boundary. A mocked servicer,
interceptor, client, transaction, or store cannot prove that boundary. A
required skipped or unavailable lane blocks completion.

## Replacement And Validation

If a weaker owner test approximates the same scenario, strengthen or rewrite
the seam test and delete the weaker test in the same test-only diff. Record
`old test -> retained seam test -> preserved dimensions` under
the admitted `ACDD_TEST_REFACTOR_EVIDENCE_ROOT`. It must be an existing,
absolute directory outside the repository; do not fall back to a repository
path or log environment values. For this Phase 2 migration its admitted value
is `/tmp/kilo/contextunity-test-refactor/recovery-phase1-statistics-baseline-20260901T125628Z-2395652`.
The writer gate rejects ledger paths outside that root and retains fail-closed
JSON validation.

Use the repository quiet command. For applicable root lanes run:

```bash
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest tests/contracts -q --tb=line --strict-markers
UV_CACHE_DIR=/tmp/contextunity-uv-cache \
  uv run --all-packages pytest tests/integration_inproc -q --tb=line --strict-markers
```

Also require Ruff, BasedPyright with zero errors and warnings, aggregate
import-mode collection, and independent review of the complete test-only diff.
