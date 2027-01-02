---
title: "ContextUnity Platform Roadmap"
doc_type: guide
---

# ContextUnity Platform Roadmap

ContextUnity delivers an open-source, modular AI service mesh across five core services (**ContextRouter**, **ContextBrain**, **ContextWorker**, **ContextShield**, **ContextForge**) and shared **Core**, **SDK**, **CLI**, and **Django** packages.

All workspace packages ship under strict lockstep versioning (`v0.X.Y`) so cross-service contracts, schemas, and runtime invariants stay compatible at every release. Live dependency waves and readiness come from [ContextUnity ACDD](https://acdd.contextunity.com) (`acdd roadmap --group-by release`).

> [!NOTE]
> ContextUnity ships continuous `0.x` minor releases (`0.6 → 0.14`) instead of one large `1.0` cutoff. Each release is a small, dependency-ordered slice you can verify in production. Report bugs or share feedback on [GitHub Issues](https://github.com/ContextUnity/contextunity/issues).

## How to read the ids

- **Domain specs** are planned work packages organized by domain in [`docs/specs/`](specs/README.md) (`platform/`, `router/`, `brain/`, `shield/`, `worker/`, `forge/`). The letter says which domain owns the work:
  `P-` platform-wide (Core types, CLI, SDK, Django, tests, deployment), `R-` ContextRouter, `B-` ContextBrain, `S-` ContextShield, `W-` ContextWorker, `F-` ContextForge.
  The number groups related work: the first digit is the layer, the last digit counts slices in that layer (`P-001`, `P-002`, then `P-101`).
- **`BKL-…`** ids are backlog ideas, research, and open questions in [`docs/specs/backlog/`](specs/backlog/) (`acdd roadmap --spec backlog`). They are not scheduled yet.
- **`AUD-…`** ids are structured codebase audits in [`docs/specs/audit/`](specs/audit/README.md).
- Commerce (`EC-`) and Knowledge Base (`BS-`) milestones live in their own repositories.

## Release order

A milestone depends only on milestones in the same or an earlier release; inside one release, ACDD orders milestones by their declared dependencies. `0.6` is a hardening release: it closes the 2026-12-03 audit findings before new capabilities build on the same code.

### `0.6` — Hardened foundations
In plain words: fix security, correctness, runtime, and deferred-audit problems in every service and the deployment scripts (`AUD-001`, `AUD-002`), finish the work Brain already started, and fold unit-test factory/matrix consolidation into each owning milestone.
- **Core, CLI & Django:** UUID token identities ([`P-001`](specs/platform/archive/P-001-token-identity-unification.md) — completed), verifier caching, signed-claim coverage, permission attenuation and gRPC transport posture (`P-003`), Core runtime drain, ADR-0020 SDK failover, discovery SCAN hygiene, dependency floors and Core test matrices (`P-311`), Django MCP security, async tool dispatch and ASGI/WSGI lifespan hardening ([`P-310`](specs/platform/archive/P-310-django-mcp-security-async-and-lifespan.md) — completed), secret-safe CLI output, manifest cleanup and exception hygiene (`P-101`), and CLI credential targeting, profile defaults, atomic secret files and CLI isolation lint (`P-102`).
- **Deferred defects, testing & deployment:** platform deferred defects closure and infrastructure mTLS/PKI hardening ([`P-309`](specs/platform/archive/P-309-platform-deferred-defects-and-infra-hardening.md) — completed), declarative in-process test harnesses (`P-301`), and hardened Ansible/Docker deployment with provisioned secrets and authenticated data stores (`P-302`).
- **Router:** operator-local CLI subscriptions, `invocation_gateway` split, SQL validation and Router model unit matrices ([`R-103`](specs/router/archive/R-103-provider-cli-subscriptions-and-sql-hygiene.md) — completed), plus registration integrity, fail-closed execution admission, outbound SSRF/async Shield hardening, Router↔Shield token seams, resource bounds, dead-code removal and Router cortex/tools unit matrices (`R-104`).
- **Brain:** Engram `CellEdge` receipts, default-off Synapse Q-aging, operator `CellEdge` curation and opt-in local embeddings ([`B-001`](specs/brain/archive/B-001-brain-phase5-receipts-aging-curation-and-local-embeddings.md) — completed), plus storage RLS role, handler authorization, synapse/embedding integrity, analytics cost/security/pagination parity, SQLite parity, dead-code removal and Brain unit matrices (`B-002`).
- **Shield, Worker, Forge:** bounded scans, fail-closed PII validation, PKI and policy-sync safety, atomic async SQLite secret store, purpose-derived keys and dead-module removal ([`S-003`](specs/shield/archive/S-003-shield-service-hardening.md) — completed); Temporal id reuse, honest health, tenant schedules and tenant-scoped sessions (`W-002`); safe redirects, CSRF/CSP and one serving-posture guard (`F-002`), plus Forge HTTP auth revocation, raw CLI JSON output, SQLite prefs rollback and honest charts ([`F-003`](specs/forge/archive/F-003-forge-auth-cli-json-and-prefs-hardening.md) — completed).

### `0.7` — Durable runtime spine
In plain words: Worker keeps workflow state across restarts, and Shield becomes a production secret store and signing authority.
- **Worker:** durable `WorkflowRunRecord` with `ADR-0008` recovery markers, five-actor registry (including scheduled Synapse aging) and Huey cron (`W-001`).
- **Shield:** ShieldVault PostgreSQL backend, project-scoped secret auth and `SecurityAudit` on every RPC (`S-001`); production Ed25519/KMS signer, the platform-admin principal, non-widening cross-tenant policy and recovery proof (`S-002`).
- **Trace artifacts:** service-principal execution trace artifacts (`P-002`).
- **CLI & run modes:** `contextunity` as the control centre that shows the commands of every installed service beside its own, with named targets (`P-103`); services that start themselves for `local up`, `light` and `full` run modes with the same features, and `local up` off by default on deployed hosts (`P-104`), both proposed in `ADR-0024`; and a per-token request limit in the shared interceptor (`P-005`).

### `0.8` — SDK, protocols, Lab and Forge foundation
In plain words: a small installable SDK, typed UI protocols, a read-only "lab" that indexes docs into Brain, and a cleaned-up Forge.
- **Packaging & contracts:** `contextunity-sdk` and the umbrella `contextunity` package with Core boundary cleanup (`P-205`), AG-UI/A2UI/GridViewSpec alignment (`P-204`), and the shared `NeuroPath`/`TaskDagPlan` vocabulary (`P-004`).
- **Headless Lab:** read-only memory kernel and the single `_doc` indexer (`B-101`).
- **Forge:** legacy store decommission and Graph Journey/UDB/Lineage views (`F-001`), and `ForgeLibrarian` drift detection driving the Lab indexer (`F-101`).

### `0.9` — Dynamic DAGs, channels, ACP and planning
In plain words: Router can run task graphs (with Worker making them durable), talk over chat channels and IDE protocols, and propose plans.
- **Orchestration:** LangGraph 1.2 pin, `TaskDagPlan` and `type: parallel` nodes, `BlackboardSticker/v1`, and Worker `RouterGraphDagWorkflow` (`R-201`).
- **Channels & coding:** `ChannelTransport` with Telegram (`R-202`), and coding-graph handles with an assistive-only ACP adapter (`R-203`).
- **Planning:** `RouterArchitect` with immune memory recall and the first `NeuroPath` checkpoint (`R-301`).

### `0.10` — Effects, tenancy and Constitution
In plain words: every external write needs a Shield decision, tenants get a lifecycle, and generated code must pass a Shield rule check.
- **Citadel security:** Effect Authorization and `ADR-0015` encrypted offload (`S-101`), and the Shield `Constitution` gate (`S-202`).
- **Multi-tenancy:** tenant lifecycle authority, instant suspend and the `tenant` CLI (`S-301`).
- **Heavy jobs:** `WorkerStrongman` budgets and encrypted output (`W-101`).

### `0.11` — Sandboxes, evaluation and security evidence
In plain words: untrusted code runs only in a sandbox, candidates get tested and audited, and keys rotate cheaply.
- **Key rotation & evidence:** KEK rotation/shadow swap, signed `_audit` findings, `SecurityEvidenceQuery` (`S-201`), and the Shield admin CLI with OTLP audit export (`S-102`).
- **Sandboxes & assurance:** `WorkerSandman` (`W-102`), `WorkerTestMan` and `WorkerAuditor` with signed `_audit` admission (`W-201`), and the candidate pipeline with the Worker CLI/SDK (`W-202`).

### `0.12` — Review queues, token economics and governed memory
In plain words: humans review candidates in Forge, token spend is measured and reconciled, and memory promotion follows signed rules.
- **Forge control plane:** security/tenant and Worker/TestMan views, Brain-owned review records and Review Queues (`F-201`).
- **Economics:** token metrics, reconciliation and release gates (`R-401`).
- **Governed memory:** promotion gates, `DualGating`, `ProblemThread`, and the Memory Linter as an Auditor policy (`B-201`).

### `0.13` — Adaptive memory, Lab Mode, path RLS and backups
In plain words: Brain learns reusable procedures, Forge Lab turns them into reviewed candidates, memory is fenced by path, and Brain gets encrypted backups.
- **Self-learning loop:** `ContextRank`, durable `Procedure BrainEngram` promotion and recall, evaluation governance CLI (`B-202`).
- **Lab Mode & HITL sync:** supervised Forge Lab Mode, HITL policy sync and `forge` CLI (`F-202`), moved after `B-202` because it consumes its procedures.
- **Isolation & recovery:** Engram path-scope RLS (`B-401`), then `ContextSnapshot/v1` encrypted backup and restore drills over the complete Brain schema (`B-301`).

### `0.14` — Portability, compression, retirement and the parity gate
In plain words: compress context, package knowledge for sharing, retire tenants with proof, migrate Brain between databases, and prove local and production behave the same.
- **Compression & portability:** TOON `ContextProjection` (`R-501`), `ContextSeed` packages and the Brain-owned Registry (`B-501`), then bidirectional SQLite ↔ PostgreSQL migration over the final Brain schema (`B-502`).
- **Verified retirement:** legal holds, owner erasure receipts and `TenantRetirementProof` (`S-302`).
- **Release gate:** C0 flag conformance, the no-mocks `PATH L`/`PATH T` parity matrix and `p95` baselines (`P-303`). Each earlier milestone already proves parity for its own seam; this gate runs the combined matrix.

## Open platform concerns (backlog)

These have no milestone yet and are tracked as backlog specs:

- Upgrade path and store migrations (`BKL-CORE-010`), protobuf/API versioning (`BKL-CORE-011`), and the extension compatibility contract (`BKL-CORE-012`).
- Service observability and SLOs (`BKL-CORE-013`) and release operations (`BKL-CORE-014`).
- Shield and Worker backup, HA and PITR (`BKL-SHIELD-006`); human user management (`BKL-CORE-007`); mTLS service identity (`BKL-SHIELD-004`).
- Durable wait-for-input workflows (`BKL-WORKER-002`) stay deferred: human gates end the run with a review item and approval starts a new workflow.

## Evolutionary Horizon (`0.15+`)

Long-term research and decentralized ecosystem capabilities follow the `0.6 → 0.14` foundation and are tracked as backlog specs in `docs/specs/backlog/` (`acdd roadmap --spec backlog`) and detailed in the [ContextUnity Manifesto](https://contextunity.dev/docs/getting-started/manifesto/):

- **Teacher–Student RLM & LoRA Hot-Swapping:** Distilling high-Q-value trajectories into lightweight LoRA adapters served with zero-downtime hot-swapping (`BKL-WORKER-003`).
- **Wire CodecNegotiation & Dialectic Memory:** Immutable-envelope payload codec negotiation (`BKL-CORE-008`), iterative depth-escalating retrieval with Spreading Activation (`BKL-BRAIN-008`), and inter-agent Peer Representations (`BKL-BRAIN-009`).
- **ContextStorage & Federated P2P Mesh:** WAL/CRDT differential edge sync (`BKL-CORE-009`), WireGuard/Tailscale P2P transport (`BKL-EXT-004`), and `ContextHub` governed seed exchange (`BKL-EXT-002`).
- **M2M Economy & Escrow:** Temporal-backed agent hiring, Shield-governed wallets, and experience tokenization (`BKL-EXT-006`).
