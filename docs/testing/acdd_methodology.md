# Agentic Contract-Driven Development / ACDD

ACDD is a development method for agentic systems where every feature is defined as a stack of contracts before it becomes production code.

It is designed for systems like ContextUnity: open, distributed, memory-driven, agent-operated, CLI-accessible, and security-first.

The core rule is simple:

> No feature is done until a human can understand it, a CLI can expose it, an agent can use it, and a test can prove it.

## 1. Golden Scenario First

Start with the observable result.

Before writing implementation code, define what “done” means in a form that can be verified.

This may be:

- a golden test;
- an acceptance scenario;
- a fixture-based regression case;
- a trace expectation;
- a CLI smoke test;
- a failure-mode scenario.

If a test cannot be written yet, write the scenario first.

The goal is not to force premature unit tests, but to prevent vague features.

A feature without a verifiable success condition is not ready for development.

## 2. Contract Documentation Second

Document the feature before implementing it.

This is not marketing documentation.

This is the human contract.

It must explain:

- goal;
- inputs;
- outputs;
- invariants;
- permissions;
- failure modes;
- expected side effects;
- validation method.

If the feature cannot be explained clearly to a human, the design is not ready.

For ContextUnity, this documentation should live close to the project knowledge layer, so agents can retrieve it later through the shared memory/documentation system.

This matches the broader ContextUnity idea: projects should not start from emptiness, but from accumulated context and reusable knowledge.

## 3. Interface Third

Define the smallest usable interface before building internals.

Usually this should be a CLI command.

For example:

```bash
contextunity memory inspect <id>
contextunity forge run <blueprint>
contextunity skill validate <skill-name>
```

The CLI is not just a user tool.

It is a design pressure test.

If the CLI command is hard to name, hard to explain, or requires too many flags, the API surface is probably too complex.

For non-CLI-first features, define the smallest equivalent interface:

* API endpoint;
* UI action;
* config entry;
* event type;
* manifest field;
* debug command.

Every non-trivial feature should still have at least one inspectable CLI/debug surface.

## 4. Agent Skill Fourth

Make the feature usable by agents before treating it as complete.

An agent skill is the agent-facing contract.

It defines when and how an agent may use the feature.

Minimum skill structure:

```md
# Skill: <name>

## Goal
What the agent can accomplish.

## Inputs
Required context, files, commands, permissions.

## Preconditions
What must be true before execution.

## Procedure
Step-by-step workflow.

## Allowed Tools
Commands, APIs, MCP tools, services.

## Validation
How the agent proves success.

## Failure Modes
What to do when execution fails.

## Output Contract
What artifact or result must be produced.
```

This is the “platform eating its own dog food” moment.

If ContextUnity exposes capabilities to agents, those capabilities must be described, constrained, executable, and testable.

This fits the manifesto’s model where agents exchange references, operate through shared memory, and write reusable procedural knowledge rather than passing uncontrolled blobs of context.

## 5. Development Last

Only now implement.

Implementation must satisfy all previous contracts:

* golden scenario passes;
* documentation remains accurate;
* interface works;
* agent skill is executable;
* failure modes are observable;
* permissions are minimal;
* traces are inspectable.

Development is not delayed for bureaucracy.

It is delayed until the target is stable enough to avoid waste.

The loop should stay short:

```text
scenario → contract → interface → skill → thin implementation → validation → refinement
```

ACDD is not waterfall.

It is a compact contract loop.

## Required Invariants

Every ACDD feature should preserve these invariants:

* works locally first;
* does not require hidden state;
* exposes inspectable behavior;
* has explicit permissions;
* has defined failure modes;
* produces auditable traces;
* keeps documentation near implementation;
* can be used by humans and agents;
* does not bypass security boundaries;
* can be validated without guessing.

For ContextUnity specifically:

* memory must be reference-oriented where possible;
* agent execution must be sandbox-aware;
* capabilities must be attenuated;
* generated code must pass policy checks;
* secrets must remain inside the owning perimeter;
* every cross-boundary action must be explicit and signed.

These invariants align with the manifesto’s security model: security is not a layer, but part of the architecture itself.

## Validation Levels

Use progressive validation instead of a single “done” flag.

```text
L0 — contract exists
L1 — interface exists
L2 — smoke test passes
L3 — golden scenario passes
L4 — agent skill executes successfully
L5 — regression test added
L6 — traces and failure modes verified
```

A feature can be merged only after the required level for its risk class is met.

Low-risk internal utility may require L2-L3.

Agent-executed or security-sensitive functionality should require L4-L6.

## Failure Modes

Every feature must define what happens when:

* context is missing;
* memory is stale;
* permissions are insufficient;
* tool execution fails;
* agent output is ambiguous;
* partial success occurs;
* external service is unavailable;
* generated code is rejected;
* validation fails;
* confidence is too low.

Failure behavior is part of the contract.

A feature that only works on the happy path is not complete.

## ACDD Contract Stack

Each feature has five contracts:

```text
1. Test Contract       — how success is proven
2. Human Contract      — how humans understand it
3. Interface Contract  — how humans operate it
4. Agent Contract      — how agents use it
5. Code Contract       — how implementation satisfies all above
```

This is the core of ACDD.

Not “write tests, then docs, then code.”

Rather:

> Build every feature as a contract stack before building it as code.

## Short Definition

Agentic Contract-Driven Development is a method for building agentic systems where every feature is specified through verifiable scenarios, human-readable contracts, usable interfaces, executable agent skills, and only then implementation.

## One-Line Formula

```text
ACDD = Golden Scenario + Human Contract + Interface Contract + Agent Skill + Implementation
```

## Final Rule

```text
If it cannot be tested, it is vague.
If it cannot be documented, it is confused.
If it cannot be exposed through an interface, it is overcomplicated.
If it cannot be used by an agent, it is not agentic.
If it cannot be audited, it is not production-ready.
```
