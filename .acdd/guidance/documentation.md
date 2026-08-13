# Documentation quality (ContextUnity)

**Leading word:** usable. Use when a task's documentation contract names a
surface, when docs and live behavior disagree, or when a reader cannot complete
the documented action.

## 1. Documentation contract

Record this in the Planner task during design/contract:

```text
<audience and question/action>
→ <canonical doc/help/API/config source>
→ <success and reject/failure behavior to explain>
→ <live contract/code/config authority>
→ <refresh or validation proof>
```

Use the source owned by the changed surface:

| Surface | Canonical documentation |
|---|---|
| Architecture / ADR / human contract | `docs/` architecture document with named owner |
| Operator CLI / MCP | shipped help, tool description, and operator runbook when needed |
| Public Python API | Google-style docstring and generated API reference when public |
| Configuration | schema/default plus the relevant configuration reference |
| Generated API / repo map | regenerate from the owned generator after public-surface changes |

## 2. Detect and classify a documentation finding

Compare the smallest named documentation source with its live authority. Record
one finding in the owning task when any of these occur:

| Finding | Evidence |
|---|---|
| **stale** | documented behavior differs from live code, contract, config, or test |
| **missing** | required action, authority, success, or failure behavior is absent |
| **unclear** | a defined reader cannot determine the next action or expected result |
| **duplicate** | two sources claim the same contract without one canonical owner |
| **unverified historical** | source lacks a current authority and cannot support a new decision |

A live contract, production caller, config schema, or test is evidence; model
prose and an old document are not.

## 3. Improve the canonical source

When the live authority gives one clear replacement, update the canonical source
in the same task:

1. State the audience's action or question first.
2. Show the smallest success example and the relevant reject/failure behavior.
3. Name the authority, scope, default, and side effect when they affect use.
4. Link to the owned contract/config/API instead of copying large schemas.
5. Remove or redirect duplicate guidance to the canonical source.

When sources conflict or the product behavior is undecided, record the finding
and route it through design/contract or the owning task decision. Resolve the product contract
before publishing a new explanation.

## 4. Verify quality

A documentation update is ready when the named audience can answer:

- What action or decision is this surface for?
- What input, authority, and default apply?
- What success result appears?
- What common reject/failure appears, and where is its owner?
- Which live contract, code, config, or test proves the claim?

Validate links, examples, commands, schemas, and generated output relevant to
the source. Record the command, artifact, or direct live citation in the task's
documentation-contract proof.

## 5. Existing documentation

Improve documentation through real touchpoints: a product change, incident,
failed operator/agent use, retrieval miss, or detected contradiction. Classify
the encountered source, repair the canonical scoped document when evidence is
clear, and route ambiguous or high-impact debt to its owning backlog/task. This
keeps current documentation trustworthy without a bulk rewrite campaign.

## 6. Derived surfaces

```bash
# API docs generator, after a public Python surface changes
python .agents/skills/griffe-api-docs/scripts/generate_api_docs.py

# Human-readable LLM bundle, only when its source docs changed
./scripts/collect-llm-context.sh
```

`collect-llm-context.sh` generates a local documentation bundle; it is not a
MemPalace sync and it must not index ContextUnity source/docs. Route Forge
refresh for changed docs through [operations-forge.md](operations-forge.md) and
close through [handoff.md](handoff.md).

## Done

The canonical source answers the documented action from current authority; its
example and failure behavior are verifiable; required generated/Forge refreshes
are recorded.
