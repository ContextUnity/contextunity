# ADR-0019: Local Platform and MCP Brain Lifecycles Are Separate

## Status

Accepted — 2026-08-13.

## Context

ContextUnity has two local composition roots that need Brain capabilities:

- `contextunity local up` starts the local platform and its long-lived Brain;
- `contextunity local mcp` starts Forge MCP for one checkout or worktree and
  needs Brain APIs for the reserved `_doc` tenant.

The two roots have different owners and lifetimes. The platform Brain may serve
multiple platform components and tenants until the operator stops the platform.
The MCP launcher is client-managed, may be started by several short-lived agent
sessions, and stops its managed Brain after the last borrower exits. A worktree
also needs isolation from the canonical checkout and from concurrent worktrees.

Brain can provide storage and exact reads without vector enrichment. Local ONNX
and SQLite-vector dependencies are installed by default, but operator
configuration, unavailable provider assets, or an unavailable vector backend may
make semantic ranking unavailable. That condition must not turn all Brain or MCP
capabilities into one startup dependency.

Forge also owns two SQLite stores that are not Brain databases:

- `forge-jobs.sqlite3` is disposable scheduler, lease, fencing, event, and
  lifecycle-receipt control-plane state;
- `code-map.sqlite` is a replaceable source-graph cache derived from the live Git
  worktree.

Combining these stores with Brain would couple different schema, transaction,
reset, corruption, and rebuild boundaries.

## Decision

### 1. `local up` and `local mcp` own separate Brain lifecycles

The current local MCP runtime uses a dedicated managed Brain endpoint and an
explicit isolated Brain SQLite path. It does not automatically borrow the Brain
started by `local up`.

```text
contextunity local up
  -> platform Brain endpoint
  -> platform Brain SQLite

contextunity local mcp
  -> managed MCP Brain endpoint
  -> isolated MCP Brain SQLite
  -> reserved `_doc` tenant
```

The MCP runtime manifest binds the managed endpoint to PID/start-time identity,
borrower leases, write-contract fingerprint, and capacity profile. The final
borrower may stop only that managed Brain. It must not stop, restart, reset, or
delete the platform Brain.

Each concurrently active worktree uses unique MCP Brain SQLite, loopback port,
and runtime directory values. Two Brain processes must never open the same SQLite
authority.

### 2. Starting `local up` does not live-migrate an active MCP session

If MCP starts first and later `local up` starts the platform Brain, both may run
in parallel because their endpoint and SQLite authorities are distinct. The MCP
session does not switch Brain endpoints while jobs or borrowers are active.

This avoids splitting `_doc` writes, receipts, and reads across authorities in
the middle of one session. A future shared-Brain mode requires an explicit
reconnect or restart boundary and a separate accepted extension to this ADR.

### 3. Embedding capability is optional; degradation is explicit

The CLI installation includes the supported local embedding dependencies by
default. Brain configuration remains authoritative and may disable enrichment.
Provider/runtime or vector-backend unavailability also produces a degraded Brain
rather than a failed Brain.

When embeddings are available, canonical `SearchCells` uses semantic/hybrid
ranking and reports `ranking_mode="semantic"`. When embeddings are disabled or
unavailable, Brain owns the transition to text-only retrieval and reports
`ranking_mode="lexical"` plus a typed `degraded_reason`.

The degraded MCP contract preserves:

- MCP startup and tool discovery;
- Forge jobs and Code Map operations;
- `_doc` source ingestion and durable lifecycle receipts;
- exact canonical `get_doc` reads;
- bounded lexical `search_docs` results.

Forge does not scan an arbitrary documentation corpus or infer degradation from
empty results. It projects Brain's terminal `SearchCells` ranking metadata. When
capability is known unavailable before search, Forge uses canonical bounded
`QueryCells(query_text=..., exact workspace scope, limit+1)` and reports the same
lexical/degraded contract.

Typed embedding-provider failures may degrade retrieval. Authentication,
authorization, malformed protocol, tenant/scope violations, and Brain transport
failures remain errors and are not converted into lexical success.

### 4. Brain, jobs, and Code Map remain separate persistence authorities

```text
live Git worktree
  -> code-map.sqlite       # derived source graph

Forge scheduler
  -> forge-jobs.sqlite3    # queue/control plane

managed MCP Brain
  -> isolated Brain SQLite # `_doc` records and Brain state
```

`mcp-reset` may delete only the explicitly resolved isolated MCP Brain and
disposable Forge jobs state after its process/path guards pass. It preserves
`code-map.sqlite` and reports whether that cache is current or needs rebuilding.
It never targets the default platform Brain SQLite.

## Consequences

- `local up` and `local mcp` may consume more memory because each can run a Brain
  process and load an embedding model independently.
- Platform Brain data and MCP `_doc` data are not automatically shared.
- MCP worktrees remain isolated and can be reset without risking platform Brain
  state.
- Missing vectors reduce ranking quality but do not remove exact documentation,
  queue, or source-graph capabilities.
- Scheduler traffic and Code Map rebuilds cannot lock or migrate Brain SQLite.
- Code Map corruption or deletion does not erase job history or Brain records;
  jobs reset does not erase Code Map.

## Alternatives considered

- **Always reuse the platform Brain.** Deferred: lifecycle ownership, startup
  ordering, credentials, reset safety, and worktree isolation are not yet one
  accepted contract.
- **Live-switch MCP to platform Brain when `local up` appears.** Rejected: active
  jobs and reads could split `_doc` authority across two databases.
- **Require embeddings for all Brain and MCP startup.** Rejected: vector ranking
  is an optional capability, while storage, exact reads, jobs, and Code Map have
  independent value.
- **Store jobs and Code Map inside Brain SQLite.** Rejected: authoritative queue
  state, derived source cache, and Brain records require independent durability,
  transaction, schema, and reset boundaries.

## Future extension: borrowed platform Brain

A future ADR extension may allow MCP to borrow an already-running platform
Brain. It must define, at minimum:

- endpoint and process identity discovery;
- authentication and bounded `_doc` credentials;
- tenant and workspace isolation;
- ownership of start, stop, restart, and reset operations;
- compatibility and capability admission;
- behavior when `local up` starts or stops during MCP sessions;
- explicit reconnect/handover and `_doc` reindex semantics;
- prohibition on deleting or treating shared platform Brain state as disposable.

Until that extension is accepted, the dedicated MCP Brain remains canonical.
