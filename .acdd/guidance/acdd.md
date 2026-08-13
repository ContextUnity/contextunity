# ContextUnity ACDD extension

This file extends the mandatory `acdd/kilo-base/v1` base; it does not restate
generic task, gate, proof-policy, or handoff semantics. The base is loaded first
through [`.acdd/kilo.yaml`](../kilo.yaml). The `acdd-kilo` plugin owns only the
independent Contract verifier. The `acdd-flow` coordinator owns Build, Review,
Test, Synthesis, and Handoff orchestration through native Kilo role launches.

## ContextUnity admission additions

Before the first production, test, proto, config, or manifest mutation, the
Planner task's Design/Contract evidence must name:

- the admitted write subset within the adapter's `production`, `tests`, and
  `documentation` ceilings; paths outside those lists are prohibited;
- the production caller, runtime gate/default, typed contract owner, authority
  scope, failure/rollback boundary, and observable readback;
- Code Map ownership/impact, ast-grep direct-writer inventory, relevant live
  source inspection, Planner authority, and bounded documentation evidence;
- every changed, prove-unchanged, deferred, and N/A ContextUnity surface with
  an owner, stable row ID, invariant, negative proof, and linked defer where
  applicable;
- the exact required command and, for storage, durable state, SQL/schema, or
  RLS claims, whether `env CU_REQUIRE_LIVE=1 ./scripts/hooks/pre-push` is
  required.

A file list, structural projection, mocked write, or green unit lane is not
Design/Contract evidence for a durable or authorization claim. Missing evidence
blocks admission.

### Hard rejects at Contract admission

Treat these as incomplete slices, not later polish:

- A schema, helper, reader, or use case with no production caller and no
  owner-linked defer (`owner` + repository-relative `path`) is not delivered.
- Handlers that construct domain use cases from raw storage
  (`UseCase(self.storage)`) instead of the composed root fail composition-root
  proof.
- Persist and reread must use one canonical snapshot projection. Omitting
  presentation fields (`title`, `reference_*`, and similar) on write while
  including them on read is a digest-identity defect.
- Prove-unchanged documentation, including root `README.md`, must remain the
  product document. Fixture, placeholder, or test debris in those paths is a
  Contract miss, not an out-of-scope content issue.
- `deferred-final-test` delays executable tests; it does not waive caller,
  wiring, persist+reread, or documentation honesty.
- Platform-maintenance behavior (for example operator `tenant='*'` in a
  maintenance helper) is not a task defect when the publication path uses the
  snapshot tenant and authority user.

## Repository-only MemPalace notes

`mempalace-cu` is a repository-local ContextUnity view. It may be used for
search, KG queries, diary reads, and concise diary notes. Its results are
candidate context only: validate them against live source and Planner authority;
they are never Contract, review, or runtime evidence. Do not mine, sync, mutate
the KG, or add corpus drawers from this repository. Planner corpus sync remains
Planner-only.
