---
name: systematic_debugging
description: MANDATORY: Framework for debugging issues in ContextUnity. Focuses on gRPC boundaries, tracing data flows, and preventing "guess-and-check" thrashing.
---

# Systematic Debugging in ContextUnity

ContextUnity is a complex ecosystem of loosely coupled gRPC services (`ContextRouter`, `ContextBrain`, `ContextShield`, etc.) running Temporal workflows and LangGraph agents. When a bug occurs, "guess-and-check" thrashing will usually break the architectural boundaries.

You MUST follow this systematic approach to debugging.

## Phase 1: Root Cause Analysis & Evidence Gathering

**Gather evidence before proposing fixes.**
Do not guess from the first line of a traceback. Do not immediately write code.

1. **Read The full Traceback**
   - ContextUnity exceptions inherit from `ContextUnityError` and use `grpc_error_handler`.
   - Look at the *source* service. Did `ContextRouter` crash because `ContextBrain` returned a `NOT_FOUND` RPC error?
   - Traceback is your map, not the destination.

2. **Instrument Boundaries (gRPC & Temporal)**
   - When the issue spans across multiple components (e.g. Django API → ContextRouter → LangGraph Node → ContextShield), you must inject logging *at the boundaries* first.
   - Example: Before assuming an LLM prompt is bad, log the exact `ContextToken` scopes and the payload entering the node.

3. **Trace Data Flow Upward**
   - Where does the bad value originate?
   - Trace up the call stack. Fix the source, not the symptom.

## Phase 2: Hypothesis & Minimal Testing

1. **Form a Single Hypothesis**
   - "I think `ContextRouter` is losing the DB tenant ID because the `ProjectBootstrapConfig` isn't passing it into the manifest compilation."
   - Be specific.

2. **Test Minimally**
   - Write a unit test, or use `ctx_shell` to execute a single CLI command confirming the state.
   - Do not bundle refactoring with your testing.

## Phase 3: Loop Protection (CRITICAL)

If a fix does not work, STOP.
Count: How many fixes have you tried?

- **If < 3 attempts:** Return to Phase 1, gather new logs, and form a NEW hypothesis.
- **If ≥ 3 attempts: STOP and question the architecture.**
  - If 3+ fixes failed, you are likely fighting a fundamental architectural constraint (e.g. Shield token validation, Python namespace isolation, or gRPC stream desync).
  - Escalate to your human partner. Provide: The error, the 3 attempted fixes, and your hypothesis on why the architecture prohibits this approach.

## Red Flags - STOP IMMEDIATELY

If you catch yourself thinking or saying:
- "Quick fix for now, investigate later"
- "Just try changing X and see if it works"
- "Add multiple changes, run tests"
- "I don't fully understand but this might work"
- "One more fix attempt" (when already tried 2+)

**These mean you must STOP and return to Phase 1.**

**Cross-Reference:** Always verify your fixes against `ContextCore rules` (see `contextunity_core_architecture`) to ensure you didn't bypass the `ContextUnit` protocol just to make a test pass.
