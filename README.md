<div align="center">

# ContextUnity

### The Open, Zero-Trust AI Service Mesh You Actually Own

**Memory · Agency · Durable Execution · Cryptographic Isolation · Read-Only Observability**

*Zero cloud provider lock-in. Zero vendor lock-in. Built for teams shipping real sovereign AI applications.*

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.13+](https://img.shields.io/badge/Python-3.13%2B-3776AB.svg)](pyproject.toml)
[![Status: Early Preview v0.5.x](https://img.shields.io/badge/Status-Early_Preview_v0.5.x-orange.svg)](docs/roadmap.md)
[![Docs: contextunity.com](https://img.shields.io/badge/Docs-contextunity.com-0F172A.svg)](https://contextunity.com/docs/)
[![ACDD Spec-Driven](https://img.shields.io/badge/Workflow-ContextUnity_ACDD-6366F1.svg)](https://acdd.contextunity.com)

[Documentation](https://contextunity.com/docs/) · [Manifesto](https://contextunity.com/docs/getting-started/manifesto/) · [Roadmap (`0.6 → 0.14`)](docs/roadmap.md) · [Architecture & ADRs](docs/architecture/index.md) · [Report an Issue](https://github.com/ContextUnity/contextunity/issues)

</div>

---

## Why ContextUnity?

Most modern "AI agent frameworks" force an uncomfortable choice:

1. **Thin prompt wrappers** that fall apart the moment you need durable retries, multi-tenant isolation, real memory beyond naive vector chunks, or an audit trail.
2. **Hosted black-box agent clouds** that lock you into one provider, burn tokens on redundant loops, and force you to hand over database credentials and private business data.

**ContextUnity** is an open-source, modular AI service mesh designed for teams building real AI products they fully own — running identically on a **single developer laptop** (SQLite + Huey + loopback gRPC) and on a **production cluster** (PostgreSQL + `pgvector` + Temporal + mTLS/KMS).

> **Early Preview (`v0.5.x`):** ContextUnity is an active open R&D and application platform already powering multiple real products in development. Contracts and manifests are stabilizing across continuous lockstep iterations (`0.6 → 0.14+`). Feedback, bug reports, and contributions are welcome on [GitHub Issues](https://github.com/ContextUnity/contextunity/issues).

---

## Architecture at a Glance

ContextUnity separates orchestration, memory, execution, security, and observability into **five typed gRPC services** speaking a single protocol (**`ContextUnit`**), while **your application code and database credentials stay strictly inside your own project perimeter**.

```mermaid
flowchart LR
    App["Your Application / Project<br/>contextunity.project.yaml<br/>(@federated_tool handlers · private DB)"]

    subgraph Mesh["ContextUnity Service Mesh (gRPC · ContextUnit · Attenuated ContextToken)"]
        Router["ContextRouter<br/>Stateless LangGraph 1.2 DAGs<br/>Model Routing · PII Masking"]
        Brain["ContextBrain<br/>5-Module Hybrid Memory<br/>Graph-First · Vector Fallback"]
        Worker["ContextWorker<br/>PATH L (Huey) / PATH T (Temporal)<br/>Durable Workflows · Sandboxes"]
        Shield["ContextShield<br/>Zero-Trust Citadel<br/>Secrets · Attenuation · Firewall"]
        Forge["ContextForge<br/>Read-Only Observability<br/>Traces · UDB · Review Queues"]
    end

    App <-->|"BiDi gRPC Stream<br/>(Intents & Tool Results)"| Router
    Router <--> Brain
    Router <--> Shield
    Router <--> Worker
    Worker <--> Brain
    Worker <--> Shield
    Forge -.->|"Read-Only Queries"| Brain
    Forge -.->|"Read-Only Queries"| Shield
    Forge -.->|"Read-Only Queries"| Worker
```

### Core Services & Workspace Packages

Every package in this repository lives in a single **uv workspace** and ships under **strict lockstep versioning (`v0.X.Y`)** — any packages sharing the same `0.X.*` minor version are guaranteed contract-compatible over gRPC and `ContextUnit`.

| Module | Package | Role | Key Capabilities |
| :--- | :--- | :--- | :--- |
| **Core Kernel** | `contextunity-core` | Shared Contracts & SDK | `ContextUnit` protobufs, `ContextToken` signing/attenuation, typed `L0–L4` boundaries, gRPC clients, manifest models. |
| **CLI** | `contextunity-cli` | Operator & Dev Shell | `contextunity local up`, config bootstrap, diagnostics, memory & manifest commands (same contracts as SDK/MCP). |
| **Django Adapter** | `contextunity-django` | Web Integration | Typed Django client integration and GridViewSpec helpers for host web apps. |
| **ContextRouter** | `contextunity-router` | Mind & Transport | Stateless LangGraph 1.2 compilation from manifests, multi-provider LLM gateway, fallback chains, `RouterShadower` PII masking. |
| **ContextBrain** | `contextunity-brain` | Flat Hybrid Memory | `Blackboard`, `BrainCell`, `CellEdges`, `BrainSynapse` (3D Q-learning), `BrainEngram` compiled surfaces, and `UniversalDebugBus` (UDB). |
| **ContextWorker** | `contextunity-worker` | Durable Execution | Engine-neutral workflows running locally (`PATH L` / Huey) or distributed (`PATH T` / Temporal) with actors & schedules. |
| **ContextShield** | `contextunity-shield` | The Citadel | Per-node capability stripping, AI firewall, prompt & secret vault, Ed25519/KMS signing, audit trail, Constitution gates. |
| **ContextForge** | `contextunity-forge` | Observability Console | Read-only Django + HTMX + GridViewSpec UI for Graph Journey, UDB cases, Context Lineage, Review Queues, and `ForgeLibrarian`. |

> **Where does domain business logic live?** Always in your own application or extension repository (e.g., Commerce PIM, Knowledge Base, or custom products). ContextUnity provides the cognitive, durable, and security substrate — never a monolith that absorbs your business domain.

---

## Core Design Principles

1. **Inversion of Control (Federated Execution):** ContextUnity never asks for your application database DSN or credentials. Agents emit typed intents; your application executes `@federated_tool` handlers inside its own perimeter over authenticated bidirectional gRPC streams ([ADR-0001](docs/adr/0001-agentic-swarm-ecosystem.md)).
2. **Manifest-First (`contextunity.project.yaml`):** Projects declare graphs, model policies, orchestration roles, and allowed toolkits in one strictly validated YAML file — zero orchestration boilerplate ([ADR-0002](docs/adr/0002-manifest-first-architecture.md)).
3. **Graph-First, Vector-Fallback Memory:** `ContextBrain` traverses spatial `scope_path`, explicit `CellEdges`, compiled `BrainEngrams`, and sparse BM25 *first*, invoking vector search only as a bounded fallback. `BrainSynapse` tracks 3D Q-values and separates agent faults from infra faults ([ADR-0011](docs/adr/0011-graph-first-vector-fallback.md), [ADR-0018](docs/adr/0018-execution-evidence-and-memory-formation.md)).
4. **Zero-Trust Capability Attenuation:** No agent holds ambient privileges. `ContextRouter` strips `ContextToken` permissions per graph node from the project manifest; gRPC interceptors and PostgreSQL Row-Level Security (RLS) enforce tenant and project isolation fail-closed ([ADR-0017](docs/adr/0017-auth-runtime-postures-and-signed-project-binding.md)).
5. **Pass-by-Reference & Encrypted Offload:** Inter-service calls pass lightweight UUID pointers rather than megabytes of raw prompts; large or sensitive artifacts offload under Shield envelope encryption ([ADR-0004](docs/adr/0004-flat-memory-as-medium.md), [ADR-0015](docs/adr/0015-encrypted-external-object-offload.md)).
6. **Graceful Degradation (`PATH L` ↔ `PATH T`):** Same manifest, same SDK methods, same payloads, same tests — from a single laptop to a production cluster ([ADR-0016](docs/adr/0016-bounded-graph-run-and-durable-goal-workflow.md)):

| Layer | Local Loopback (`PATH L`) | Production Cluster (`PATH T`) |
| :--- | :--- | :--- |
| **Memory (`ContextBrain`)** | SQLite + optional `sqlite-vec` | PostgreSQL + `pgvector` + RLS |
| **Execution (`ContextWorker`)** | Huey / in-process durable runner | Temporal Server |
| **Service Discovery** | In-memory / loopback | Redis + gRPC |
| **Security (`ContextShield`)** | Local HMAC / dev signer | Ed25519 / KMS + mTLS + ShieldVault PG |

---

## 5-Minute Quickstart

Requires **Python 3.13+** and **[uv](https://docs.astral.sh/uv/)**.

```bash
# 1. Clone and install all workspace packages
git clone https://github.com/ContextUnity/contextunity.git
cd contextunity
uv sync --all-packages

# 2. Install local Git quality hooks (pre-commit + pre-push)
./scripts/install-hooks.sh

# 3. Mint local development keys (via mise, or set env vars per .env.example)
mise run mint-hmac
mise run mint-shield

# 4. Boot the full local loopback mesh (Router, Brain, Worker, Shield, Forge)
uv run contextunity local up
```

### Connecting a Project (`contextunity.project.yaml`)

```yaml
apiVersion: "contextunity/v1alpha8"
project:
  id: "my-app"
  name: "My Sovereign AI App"

router:
  default_graph: "assistant"
  config:
    models:
      llm:
        default: "openai/gpt-4o-mini"
  graph:
    assistant:
      template: "local"
      nodes:
        - name: "responder"
          type: "agent"
          tools:
            - "federated:InventoryToolkit.lookup_sku"
```

Your app connects over the SDK, registers `@federated_tool` handlers over a BiDi stream, and never exposes internal database credentials to the AI mesh.

---

## Platform Roadmap (`0.6 → 0.14` & `0.15+`)

ContextUnity ships as **continuous, dependency-ordered lockstep iterations (`0.6 → 0.14+`)** rather than a single monolithic `1.0` cutoff. Every minor release delivers a compact, verifiable vertical slice across coupled services with zero backward release dependencies.

### Near-Term Releases

| Release | Focus | What Ships |
| :--- | :--- | :--- |
| **`0.6`** *(Next)* | **Hardened Core, Local Brain & Dev Spine** | Unified token UUIDs (`P-001`), secret-safe CLI diagnostics & live BiDi contract (`P-101`), local CLI provider subscriptions (`claude`/`codex`/`gemini`) & SQL guards (`R-103`), in-process test harnesses (`P-203`), Brain Phase-5 receipts, Q-aging & default local embeddings (`B-001`). |
| **`0.7`** | **Durable Runtime Spine** | Worker CAS-versioned `WorkflowRunRecord` + `ADR-0008` recovery provenance + Huey cron (`W-001`), ShieldVault PostgreSQL + live secret auth + `SecurityAudit` (`S-001`), Ed25519/KMS signer (`S-002`), service-principal trace artifacts (`P-002`). |
| **`0.8`** | **SDK, Live UI & Headless Lab** | Lightweight `contextunity-sdk` + umbrella `pip install contextunity` metapackage (`P-205`), AG-UI/A2UI protocol alignment (`P-204`), Headless Lab CLI/`lab://` MCP memory kernel (`B-101`), Forge Graph Journey / UDB / Lineage views (`F-001`) & `ForgeLibrarian` (`F-101`). |
| **`0.9`** | **Dynamic DAGs, Channels & ACP** | Stateless LangGraph 1.2 inline/durable Task DAGs, `type: parallel` batch nodes & `BlackboardSticker` admission (`R-201`), bidirectional channel connectors + Telegram adapter (`R-202`), ACP coding-graph adapter (`R-203`), `RouterArchitect` with Immune Memory Recall & `"verifier"` role (`R-301`). |

### Subsequent Track (`0.10 → 0.14`)

- **`0.10` — Citadel Effects, Tenancy & Constitution:** Paired Shield Effect Authorization & `ADR-0015` encrypted offload (`S-101`), multi-tenant lifecycle & `tenant` CLI (`S-301`), `WorkerStrongman` heavy-job budgets (`W-101`), Shield `Constitution` AST gate + non-configurable `HarmlessInvariant` floor (`S-202`).
- **`0.11` — Sandboxed Execution, Eval Gates & Audit:** O(1) KEK shadow-swap rotation & signed `_audit` (`S-201`), Shield admin CLI + OTLP audit export (`S-102`), ephemeral Linux `WorkerSandman` sandbox (`W-102`), `WorkerTestMan`/`WorkerAuditor` (`W-201`), autonomous candidate pipelines (`W-202`).
- **`0.12` — Forge HITL, Economics & Governed Memory:** Forge Security/Tenant & Worker/TestMan views + Review Queues emitting Brain outcome feedback (`F-201`), Router token economics reconciliation (`R-401`), `DualGating` + first-class `no-change` states + `Memory Linter` (`B-201`), Supervised Lab Mode & HITL policy sync (`F-202`).
- **`0.13` — Adaptive Memory, Backups & Path RLS:** Derived `ContextRank`, durable Procedure auto-recall & default-off `epsilon-greedy` exploration (`B-202`), encrypted `ContextSnapshot/v1` backup/restore drills (`B-301`), Engram path-scope PostgreSQL RLS isolation (`B-402`).
- **`0.14` — Portability, Compression & Prod Parity:** Production TOON `ContextProjection` & `EngramIndex` pinning (`R-501`), signed `ContextSeed` universal packages & local-first Registry (`B-501`), bidirectional SQLite ↔ PostgreSQL migration (`B-502`), verified multi-owner tenant retirement & legal holds (`S-302`), and live no-mocks `PATH L`/`PATH T` parity & `p95` baseline gate (`P-110`).

### Evolutionary Horizon (`0.15+`)

Long-term research tracks live in [`docs/plans/backlog/`](docs/plans/backlog/): Teacher–Student RLM & LoRA hot-swapping, wire-level `CodecNegotiation` (Immutable Envelope / Mutable Payload), `Dialectic` depth-escalating retrieval & Spreading Activation, inter-agent Peer Representations, `ContextStorage` CRDT edge sync, WireGuard/Tailscale P2P mesh, and M2M Economy / Temporal Escrow.

👉 Read the full narrative in **[docs/roadmap.md](docs/roadmap.md)** or inspect all 39 executable milestone specs in **[docs/milestones/](docs/milestones/)**.

---

## Where the Documentation Lives

| Resource | Location | What You'll Find |
| :--- | :--- | :--- |
| **Documentation Website** | [contextunity.com/docs](https://contextunity.com/docs/) | Searchable guides, Manifesto, service deep dives, and synced architecture docs. |
| **ACDD Spec-Driven Engine** | [acdd.contextunity.com](https://acdd.contextunity.com) | The open-source spec, code-map, and verification workflow powering this repo. |
| **Architecture & Contracts** | [`docs/architecture/`](docs/architecture/index.md) | Service boundaries, `ContextUnit` protocol, `L0–L4` type boundaries, security model, local/prod parity. |
| **ADRs** | [`docs/adr/`](docs/adr/index.md) | Accepted Architecture Decision Records (`ADR-0001` through `ADR-0019`). |
| **Live Milestones & Backlog** | [`docs/milestones/`](docs/milestones/) · [`docs/plans/backlog/`](docs/plans/backlog/) | Executable ACDD milestone contracts (`0.6 → 0.14`) and `0.15+` research specs. |
| **Testing & Quality Gates** | [`TESTS.md`](TESTS.md) · [`docs/testing/independent-review.md`](docs/testing/independent-review.md) | Test taxonomy, markers, in-proc vs live suites, and review criteria. |
| **Release & Lockstep Versioning** | [`docs/development/release.md`](docs/development/release.md) | Lockstep `v0.X.Y` release process across all workspace packages on PyPI. |

---

## Contributing & Community

We welcome contributors — whether you are fixing a bug, improving docs, adding a model/channel adapter, or tackling a milestone in [`docs/milestones/`](docs/milestones/).

### Development Workflow & Quality Bar

ContextUnity enforces strict, automated engineering gates so every PR stays clean and verifiable:

1. **Fork & install workspace + hooks:**
   ```bash
   uv sync --all-packages
   ./scripts/install-hooks.sh
   ```
2. **Run local quality gates before opening a PR:**
   ```bash
   # Lint & strict typing (0 errors required)
   uv run ruff check packages/ services/ scripts/ tests/
   uv run basedpyright --level error

   # Changed-owner lightweight test suite (same gate as pre-push hook)
   python3 scripts/test_gate.py pre-push

   # Regenerate protobuf stubs when editing packages/core/protos/
   uv run python scripts/build_protos.py
   ```
3. **Run ACDD architectural linting & keep AI-assisted coding predictable:**
   - ContextUnity uses [**ACDD**](https://github.com/ContextUnity/contextunity-acdd) (`.acdd/lint/zones.yaml`, `.acdd/lint/rules.yaml`, and executable inline `` ```acdd-rule `` blocks in architecture docs) to enforce module isolation, graph boundaries, AST security guards, and doc-to-code symbol integrity so both human and AI contributors operate against machine-checked contracts rather than implicit conventions:
     ```bash
     # Validate manifests, lint rules, and documentation links/invariants
     acdd validate && acdd docs check && acdd lint --categories arch,docs
     ```
   - Before making architectural or cross-module edits, inspect dependencies and invariants via `acdd query overview|search|inspect|impact` (or the ACDD MCP tools).
4. **Follow repository contracts:**
   - All shared JSON/gRPC contracts live in `contextunity.core` ([type-boundaries.md](docs/architecture/type-boundaries.md)).
   - Never bypass tenant/project isolation or introduce silent `except Exception` swallows ([delivery-readiness.md](docs/architecture/delivery-readiness.md)).
   - Include focused regression tests covering both happy and fail-closed paths ([TESTS.md](TESTS.md)).
   - For AI-assisted contributors, follow [`AGENTS.md`](AGENTS.md) and [`docs/AGENTS.md`](docs/AGENTS.md) for ACDD workflow conventions, verified symbol links, and canonical `INV-*:` invariants.

### Issues, Ideas & Security

- **Bugs & Feature Requests:** Open a ticket on [GitHub Issues](https://github.com/ContextUnity/contextunity/issues).
- **Roadmap & Architecture Discussions:** Check [`docs/milestones/`](docs/milestones/) and [`docs/adr/`](docs/adr/index.md) before proposing large structural changes.
- **Security Vulnerabilities:** Please report security issues privately via GitHub Security Advisories rather than posting exploit details in public issues.

---

## License

Licensed under the **Apache License 2.0** — see [LICENSE](LICENSE) for full terms.
