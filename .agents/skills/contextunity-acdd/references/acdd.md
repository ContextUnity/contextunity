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

Gate procedure: global `acdd-flow` plus [`.acdd/kilo.yaml`](../../../.acdd/kilo.yaml).
Profile: `design/v1` → `contract/v1` → `build/v1` → `review/v1` → `handoff/v1`.

## Design / contract before implementation

Complete [evidence-routing.md](evidence-routing.md) and fill the owning task from
`planner/.acdd/templates/task.md`. The template owns matrix shape. Before the
first production code/test/proto/config/manifest edit it must contain:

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
- checked pre-implementation tool evidence.

Unresolved decision rows, chat-only planning, a file list, schema-only proposal,
unresolved duplicate authority, or missing production caller blocks
`design/v1` / `contract/v1`. A valid domain value named `unknown` is not an
unresolved decision and must not be renamed to game the validator. Use
[architecture-review.md](architecture-review.md) to populate the matrices for
control-plane, persistence, async, security, or shared-contract risk.

## Documentation contract

Record the documentation contract in the Task execution contract before code:

```text
<audience> → <canonical doc/help/API/config source>
→ <inputs, outputs, authority, effects, failures to explain>
→ <refresh or validation proof>
```

Choose the source already used by the affected surface. This contract defines
the documentation work at design/contract; implementation updates it with the
behavior change and records refresh proof at build/handoff.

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
2. Complete `design/v1` + `contract/v1`, product/documentation contracts, and
   architecture matrices in the Planner task.
3. Add the smallest cross-boundary red test (`contract/v1` executable-proof).
4. Implement contract, resolver, production caller, gate, and observable result
   (`build/v1`).
5. Use root `tdd`; follow [testing.md](testing.md) for widening gates.
6. Implement the documentation contract with [documentation.md](documentation.md).
7. Generate review scope from all matrix `change` and `prove unchanged` owners.
8. At review state, load [review.md](review.md); do not preload it during
   design/contract.
9. At closure state, load [handoff.md](handoff.md); do not preload it during
   design or implementation.

## Done

Production slice reachable; fail-closed and compositional proofs green; review
scope complete; blockers empty; Planner status and evidence honest.
