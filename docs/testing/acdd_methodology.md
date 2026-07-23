# Architecture-contract driven development

ContextUnity work is complete only when an architecture slice works through a
real production path. The canonical Definition of Done is
`../../planner/roadmap/TASK_DEFINITION_OF_DONE.md`; this page summarizes the
engineering loop and does not override it.

## Required slice

1. Define or update the typed contract (protobuf, manifest, SDK, config, or
   service interface).
2. Resolve configuration and dependencies in the supported runtime stage.
3. Wire a real caller to the implementation.
4. Enforce the feature gate, security boundary, and payload/path constraints.
5. Test success, gate-off, rejection, missing evidence, and failure propagation.
6. Update operator/developer docs and the planner task journal.

A schema, Pydantic model, helper, fixture, or config key without a production
reader/caller is not a delivered slice. Compatibility wrappers do not replace
updating the actual call site.

## Interface expectations

Use the interface required by the product flow: gRPC and/or CLI are primary;
MCP is added when an agent workflow needs it. An agent skill is not mandatory
for every internal function. When a skill or MCP tool is part of the feature,
it must call the same typed/runtime contract rather than reimplementing it.

## Test matrix

At minimum, include:

- normal success through the runtime entrypoint;
- disabled gate/default behavior;
- invalid/missing configuration before external provider calls;
- unauthorized tenant/scope and cross-tenant attempts;
- malformed or oversized payload/path input at trust boundaries;
- dependency timeout/error translation and cleanup;
- serialization/adapter round trips when contracts cross gRPC;
- local/production parity for affected stores or engines.

Use the smallest relevant test lane during iteration, then the repository
pre-push/full lane required by `.agents/skills/contextunity-acdd/references/testing.md` before
handoff. Passing only the happy path is insufficient.

## Review questions

- Which concrete entrypoint reaches the new code?
- Which config field does that path read, and when is it resolved?
- What prevents tenant, scope, path, or payload widening?
- What happens when the gate is off or evidence is missing?
- Are docs describing implemented behavior or a target?
- Are blockers empty before planner status is changed to done?
