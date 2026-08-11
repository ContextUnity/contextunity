# ADR-0004: Flat Memory as Medium

## Status
Accepted

## Context
Agents often treat memory as a peripheral—calling a specific "save" or "load" tool when they deem it necessary. This leads to fragmented context, missed insights, and a reliance on the agent's explicit decision to remember something.

Separately, Blackboard, execution graphs, and durable Brain entities were easy to
collapse into one “shared board” metaphor. That produced two failure modes:
classical opportunistic board scheduling, and a dualism where Blackboard and
graph coordination competed as parallel buses.

## Decision
**Flat Memory is the Medium**. Memory is not a manual tool call; it is the shared medium in which agents operate natively.

"Flat" describes the shared cognitive medium and canonical provenance model, not a requirement that every access path use one physical table or ignore derived structure. CellEdges, BrainEngrams, and regeneratable Engram Views may organize and compile that medium while BrainCells and evidence remain auditable sources.

**Three complementary layers**, not one store and not two competing buses:

```text
Memory (durable):
  Cell ──Edge── Cell
       ↑ compile
     Engram  ──────────►  node context (CompilerAutoInject / cascade)
  Synapse  ─────────────►  signal “which route/action worked”
  Conversation History ─►  immutable session evidence (not a Cell)

Active cells (hot):
  Sticker ──owner_ref──► Cell / Engram / artifact / contribution / …

Graph (runtime):
  Node admission / CoordinationFrame / Architect
       ← reads declared conditions + optional Synapse Q
       ← may activate on sticker_kind in menu
```

| Layer | What it is | What it is not |
|---|---|---|
| **Memory** | Durable cognitive material and evidence | Hot menu; execution topology |
| **Active cells** | TTL Blackboard + scoped sticker menu | Durable knowledge; Event Bus; self-scheduler |
| **Graph** | Who may start, join, route, inject | CellEdge semantic graph; sticker link store |

### Memory subsystems and how a node/agent uses them

| Subsystem | Role | How a node/agent consumes it |
|---|---|---|
| **BrainCell** | Atomic durable fact/doc/chunk | Prefer via Engram; else bounded cell read after cascade/seed |
| **CellEdges** | Semantic relations **between Cells** | **Not** execution edges and **not** sticker links. Primary: graph-first cascade after seed ([ADR-0011](0011-graph-first-vector-fallback.md)) inside CompilerAutoInject. Explicit: `TraverseCellGraph` (Router platform tool / CLI / MCP `traverse_cell_graph`). Not “only Search” — Search/seed finds entry cells; traverse expands relations |
| **BrainSynapse** | Experience / Q learning | Query / UpdateSynapseQ to bias route/tool choice; does **not** build graphs (RouterArchitect does) |
| **BrainEngram** (+ View / Index) | Compiled wiki-first product | Default node context surface ([ADR-0010](0010-wiki-first-compilation.md)); expand to cells/edges only on demand |
| **Conversation History** | Immutable session records | Timeline / synthesis provenance; not injected as raw transcript into every node |
| **Blackboard sticker** | Hot currency pointer | Menu list + batch-by-id; optional `owner_ref` into a durable subsystem above |
| **Execution Trace / UDB** | Journey / negative experience | Separate authorities ([ADR-0014](0014-execution-trace-udb-observability-boundary.md)); a **consumer graph** may subscribe to UDB-class streams — that is not Blackboard |

**CellEdges usage rule (explicit):**

1. **Passive (preferred for nodes):** manifest / CompilerAutoInject runs the
   graph-first cascade → seed → CellEdges traverse → reverse Engram lookup →
   budgeted Engram context on the node. The agent does not hand-walk edges.
2. **Active (when the agent must drill):** call `TraverseCellGraph` with a
   bounded seed, hop/relation/result budget — same contract as MCP/CLI.
3. **Do not** model CellEdges as Blackboard sticker relations or as Task-DAG
   edges. Those are different graphs with different owners.

### Blackboard boundary (active-cell layer)

The ContextUnity **Blackboard** must not be confused with the classical
Blackboard System from symbolic multi-agent research. In that architecture,
specialist agents watch a shared problem state, decide when they can contribute,
and incrementally modify a common solution; the blackboard is therefore both a
knowledge workspace and an opportunistic coordination mechanism.

Here Blackboard is only the **active-cell** layer: tenant-scoped, TTL-managed,
deliberately non-durable (`UNLOGGED`) hot pointers/payloads plus a scoped
metadata menu. Durable handoff stays in its owning memory record. Crash or TTL
expiry means "no longer current", never "lost"
([ADR-0008](0008-recovery-is-not-continuity.md)).

**Graph-owned conditions over active cells:**

| Concern | Owner |
|---|---|
| Who may start / which node is admitted | Router graph admission (declared conditions) |
| Strict fan-in of known parallel slots | Router `CoordinationFrame` + `GraphContribution` (Phase 4; shipped) — one graph-owned condition over board refs |
| Hot payload bytes / PassByRef | Blackboard |
| Menu of current stickers in a scope | Bounded scoped metadata list (required; RPC not yet shipped) |
| Activation when a sticker kind appears | Declared graph condition over the menu (deterministic rule, chaotic timing). Agents do not self-admit |
| Typed domain streams (example: UDB) | Owning domain + dedicated consumer graph/node — not Blackboard-as-event-bus |
| Classical multi-round board controller | **Superseded** |

Brain remains a control/query service, not a real-time message broker
([ADR-0005](0005-hybrid-grpc-brain.md)). Graph runtime may evaluate menu
conditions by bounded list (or Router-local notify on write). Brain-side
watch/subscribe, long-poll, lease, CAS, task-queue and tenant-wide listing on
Blackboard remain forbidden.

**Active-cell sticker contract (`BlackboardSticker/v1`).** Storage today already
has `id`, `tenant_id`, `scope_path`, `content`, free-form `metadata`,
`ttl_until`, `created_by`, `created_at`. Menu and activation need a closed
sticker projection (initially as typed `metadata` fields; first-class columns
may follow without changing the contract):

| Field | Required | Meaning |
|---|---|---|
| `id` | server | Record UUID |
| `tenant_id` | server | From verified ContextToken — never trusted from writer body on list |
| `scope_path` | yes | Non-empty ltree; list bound must be non-empty and within caller scope |
| `sticker_kind` | yes for menu-visible | Namespaced kind used by graph activation filters |
| `label` | no | Short display string (bounded length) |
| `content_hash` | yes when `content` non-empty | `sha256:…` of content; menu returns hash, never payload |
| `ttl_until` | derived | Currency deadline; null means no expiry |
| `created_at` / `created_by` | server / optional | When / which node·agent·principal wrote |
| `owner_ref` | no* | `{owner_kind, owner_id}` durable owner (cell, engram, conversation record, artifact, …) |
| `graph_run_id` | no | Bind to one GraphRun when relevant |
| `dag_id` / `producer_node_id` / `attempt_id` | no | Producer correlation |
| `group_id` / `slot_id` | together or absent | Fan-in specialization aligning with `CoordinationFrame` |
| `score` | no | Advisory menu rank only — never sole admission authority |

\*If the work must survive TTL, `owner_ref` is required for recovery; a gate that
depends only on sticker presence is invalid for durable work.

Initial platform `sticker_kind` values: `handoff`, `contribution`, `request`,
`result`, `note`. Project/extension kinds must be namespaced and allowlisted at
C2/C3. Unknown kinds fail closed on write when the sticker is menu-visible.

**Invariants:**

1. Tenant comes from verified identity; cross-tenant stickers reject.
2. List requires non-empty `scope_path` bound, result cap, deterministic order
   (`score` desc nulls-last, then `created_at` desc), metadata-only rows.
3. Payload fetch remains batch-by-id `ReadBlackboard`.
4. Graph admission may match `sticker_kind` (+ optional filters) in scope —
   declared condition, not agent self-scheduling.
5. `score` never admits a node by itself.
6. `group_id`/`slot_id` are valid only together and only as the fan-in
   specialization; they do not replace `CoordinationFrame` accounting.
7. TTL expiry drops the hot sticker; recovery is a new write or projection over
   `owner_ref` / durable owners.
8. Opportunistic classical board scan (tenant-wide, watch-to-self-schedule,
   discover fan-in without declared slots) remains forbidden.
9. CellEdges are never sticker-to-sticker links; stickers point at owners via
   `owner_ref` only.

This distinction follows the symbolic-versus-neural coordination taxonomy in
the 2025 [Agentic AI survey](https://arxiv.org/html/2510.25445v1), while keeping
ContextUnity's product semantics authoritative.

## Alternatives considered
* Explicit "MemorySave" and "MemorySearch" tools as the only memory interface.
  (Rejected: friction; misses CompilerAutoInject / cascade.)
* Classical Blackboard controller as the coordination owner.
  (Rejected/superseded: graph admission + CF + menu conditions.)
* Treating CellEdges as execution edges or sticker relations.
  (Rejected: different owners and semantics.)
* Treating BrainSynapse as GraphBuilder.
  (Rejected: Synapse is learning signal; Architect/compiler owns topology.)

## Consequences
* PassByRef, Blackboard, Synapse lookup, and graph-first Engram injection must be
  baked into core execution loops ([ADR-0010](0010-wiki-first-compilation.md),
  [ADR-0011](0011-graph-first-vector-fallback.md)).
* Agents accumulate and use memory through the medium; every node value or Trace
  record is not automatically a BrainCell
  ([ADR-0018](0018-execution-evidence-and-memory-formation.md)).
* Flat Memory fields are not blanket-encrypted merely to exercise a crypto
  surface ([ADR-0015](0015-encrypted-external-object-offload.md)).
* Product surfaces (MCP/CLI/ACP) project the same three layers: inject/traverse
  for durable memory, menu+read for active cells, graph admission for runtime.

## Non-goals
* Creating a monolithic, unindexed dump of all text (Memory is flat but highly structured via graph/edges).
* Eliminating all explicit semantic search (search still seeds; contextual memory is injected passively).
* Implementing a classical opportunistic Blackboard scheduler where agents watch
  the board and self-admit.
* Adding Brain-side Blackboard watch/subscribe, long-poll, compare-and-set,
  lease, task-queue, or tenant-wide listing; or treating Blackboard as a
  durable event ledger / generic Event Bus.
* Replacing `CoordinationFrame` fan-in accounting with menu listing alone.
* Replacing CellEdges traverse with Search-only access, or replacing Engram
  injection with raw cell dumps by default.
* Defining external object-storage encryption, key epochs, or rotation; those
  belong to ADR-0015.
