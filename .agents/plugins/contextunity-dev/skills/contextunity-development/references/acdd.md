# Agentic Contract-Driven Development (ACDD)

**Leading word:** vertical slice. Use for new features and product-flow changes.
Runtime-path proof, not issue closure, defines success.

ACDD builds a feature as a short contract stack before and with its code:

```text
golden scenario → product contract → documentation contract
→ smallest justified interface → implementation proof
```

The product contract names typed inputs and outputs, invariants, authority,
side effects, failure/rollback behavior, and observable proof. The documentation
contract names the audience, canonical source, behavior to explain, and refresh
or validation proof. The architecture matrices, production caller, fail-closed
paths, and gates make those contracts real in ContextUnity.

## G0 before implementation

Complete [evidence-routing.md](evidence-routing.md) and fill the owning task from
`planner/roadmap/TASK_ACDD_TEMPLATE.md`. The template is the sole owner of matrix
shape. Before the first production code/test/proto/config/manifest edit it must
contain:

- product outcome, typed inputs/outputs and invariants, production path,
  authority/gate/default, side effects, failures/rollback, and observable proof;
- documentation audience, canonical source, behavior to explain, and refresh or
  validation proof;
- changed/prove-unchanged/deferred surfaces;
- completed contract-propagation, authority/identity, and
  lifecycle/alternate-path matrices with stable row IDs, resolved/deferred/N/A
  status, invariants, and negative proof IDs;
- named red/compositional tests and affected suites;
- generated review scope and exact gate commands;
- checked G0 tool evidence.

Unresolved decision rows, chat-only planning, a file list, schema-only proposal,
unresolved duplicate authority, missing production caller, or absent independent
verifier PASS blocks G0. A valid domain value named `unknown` is not an unresolved
decision and must not be renamed to game the shape validator. The G0 author must
stop before checking G0; a different read-only agent/session verifies it. Use
[architecture-review.md](architecture-review.md) to populate the matrices for
control-plane, persistence, async, security, or shared-contract risk.

## Documentation contract

Record the documentation contract in the Task execution contract before code:

```text
<audience> → <canonical doc/help/API/config source>
→ <inputs, outputs, authority, effects, failures to explain>
→ <refresh or validation proof>
```

Choose the source already used by the affected surface: operator help/runbook,
public API reference or docstring, config reference, architecture contract, or
product documentation. This contract defines the documentation work at G0;
implementation updates it with the behavior change and records the required
refresh at G3.

## Coverage and surfaces

Map existing gRPC/SDK, CLI, graph/Worker, storage, and product MCP callers before
inventing a surface. Prefer extend-in-place.

| Surface | Default |
|---|---|
| gRPC/SDK | Platform default |
| CLI | Operator surface when non-trivial |
| Product MCP | Only for a real consumer |
| Graph/Worker | When execution is graph/job driven |

## Loop

1. Define golden success, gate-off, and fail-closed outcomes.
2. Complete G0, the product and documentation contracts, and the architecture
   matrices in the Planner task.
3. Add the smallest cross-boundary red test.
4. Implement contract, resolver, production caller, gate, and observable result.
5. Use root `tdd`; follow [testing.md](testing.md) for widening gates.
6. Implement the documentation contract with [documentation.md](documentation.md):
   update the named docs/config examples and record its refresh or validation
   proof.
7. Generate review scope from all matrix `change` and `prove unchanged` owners.
8. At review state, load [review.md](review.md); do not preload it during G0.
9. At closure state, load [handoff.md](handoff.md); do not preload it during
   design or implementation.

## Done

Production slice reachable; fail-closed and compositional proofs green; review
scope complete; blockers empty; Planner status and evidence honest.
