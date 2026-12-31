<div align="center">

# ContextUnity

### The Open, Zero-Trust AI Service Mesh You Actually Own

**Memory · Agency · Durable Execution · Cryptographic Isolation · Read-Only Observability**

*Zero cloud provider lock-in. Zero vendor lock-in. Built for teams shipping real sovereign AI applications.*

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python 3.13](https://img.shields.io/badge/Python-3.13-3776AB.svg)](pyproject.toml)
[![Status: Alpha v0.6.1](https://img.shields.io/badge/Status-Alpha_v0.6.1-orange.svg)](docs/roadmap.md)
[![Docs: contextunity.com](https://img.shields.io/badge/Docs-contextunity.com-0F172A.svg)](https://contextunity.com/docs/)
[![ACDD Spec-Driven](https://img.shields.io/badge/Workflow-ContextUnity_ACDD-6366F1.svg)](https://acdd.contextunity.com)

[Documentation](https://contextunity.com/docs/) · [Manifesto](https://contextunity.com/docs/getting-started/manifesto/) · [Roadmap](docs/roadmap.md) · [Architecture & ADRs](docs/architecture/index.md) · [Report an Issue](https://github.com/ContextUnity/contextunity/issues)

</div>

> [!WARNING]
> **ALPHA · `v0.6.1-alpha`** — Active R&D, not ready for production use yet. Contracts and manifests still change between lockstep minor releases; see the [roadmap](docs/roadmap.md).
>
> Ready to use today: [ACDD](https://acdd.contextunity.com) · [GridViewSpec](https://gridviewspec.contextunity.com). Feedback and bug reports are welcome on [GitHub Issues](https://github.com/ContextUnity/contextunity/issues).

---

## Why ContextUnity?

Most modern "AI agent frameworks" force an uncomfortable choice:

1. **Thin prompt wrappers** that fall apart the moment you need durable retries, multi-tenant isolation, real memory beyond naive vector chunks, or an audit trail.
2. **Hosted black-box agent clouds** that lock you into one provider, burn tokens on redundant loops, and force you to hand over database credentials and private business data.

**ContextUnity** is an open-source, modular AI service mesh for teams building AI products they fully own. The same manifest runs on a **single developer laptop** (SQLite, the local Huey engine, loopback gRPC) and on a **server deployment** (PostgreSQL + `pgvector`, Temporal, Redis, optional gRPC TLS).

---

## Architecture at a Glance

ContextUnity separates orchestration, memory, execution, and security into **typed gRPC services** that speak one protocol (**`ContextUnit`**), plus a read-only web console. **Your application code and database credentials stay inside your own project perimeter.**

```mermaid
flowchart LR
    App["Your Application / Project<br/>contextunity.project.yaml<br/>(@federated_tool handlers · private DB)"]

    subgraph Mesh["ContextUnity Service Mesh (gRPC · ContextUnit · Attenuated ContextToken)"]
        Router["ContextRouter<br/>LangGraph graphs compiled from manifests<br/>Model routing · PII masking"]
        Brain["ContextBrain<br/>Hybrid memory<br/>Graph-first · Vector fallback"]
        Worker["ContextWorker<br/>PATH L (Huey) / PATH T (Temporal)<br/>Durable workflows · Schedules"]
        Shield["ContextShield<br/>Tokens · Secrets · Firewall"]
        Forge["ContextForge<br/>Read-only observability<br/>Traces · Debug cases"]
    end

    App <-->|"BiDi gRPC Stream<br/>(Intents & Tool Results)"| Router
    Router <--> Brain
    Router <--> Shield
    Router <--> Worker
    Worker <--> Brain
    Worker <--> Shield
    Forge -.->|"Read-only queries"| Brain
```

### Services and Workspace Packages

Every package lives in one **uv workspace** and ships under **lockstep versioning** (`v0.X.Y`, currently `0.6.1`); packages that share a version are contract-compatible over gRPC and `ContextUnit` ([release process](docs/development/release.md)).

| Module | Package | Role | Available now (`0.6.1`) |
| :--- | :--- | :--- | :--- |
| **Core Kernel** | `contextunity-core` | Shared contracts & SDK | `ContextUnit` protobufs, `ContextToken` signing and attenuation, typed `L0–L4` boundaries, gRPC clients and TLS helpers, manifest models (`contextunity/v1alpha10`). |
| **CLI** | `contextunity-cli` | Operator & dev shell | `contextunity local init` / `local up`, configuration bootstrap, `status`, `router validate`, memory, debug-case, tenant, and fault-spool commands. |
| **Django Adapter** | `contextunity-django` | Web integration | Typed Django client integration and GridViewSpec helpers for host web apps. |
| **ContextRouter** | `contextunity-router` | Orchestration & model gateway | LangGraph graph compilation from manifests, standalone tools, multi-provider LLM gateway with fallback, `RouterConductor` model selection, PII masking (`cortex/shadower`), federated tool dispatch. |
| **ContextBrain** | `contextunity-brain` | Hybrid memory | `Blackboard`, `BrainCell`, `CellEdges`, `BrainSynapse` Q-values, Engrams, and `UniversalDebugBus` (UDB) debug cases on SQLite or PostgreSQL + `pgvector`. |
| **ContextWorker** | `contextunity-worker` | Durable execution | Engine-neutral workflows on the local Huey engine (`PATH L`) or Temporal (`PATH T`), with schedules. |
| **ContextShield** | `contextunity-shield` | Security authority | Session-token issuance (HMAC / Ed25519), project PKI and policy sync, prompt firewall, secret storage backends, token revocation. |
| **ContextForge** | `contextunity-forge` | Observability console | Read-only Starlette + GridViewSpec UI for agents, traces, memory statistics, and UDB debug cases. |

**Planned** capabilities are owned by milestones and are not in the current code:

| Capability | Milestone | Release |
| :--- | :--- | :--- |
| ShieldVault PostgreSQL secret backend and `SecurityAudit` trail | [`S-001`](docs/specs/shield/S-001-shieldvault-pg-auth-parity-and-audit.md) | `0.7` |
| Production Ed25519/KMS signer wiring and cross-tenant policy authority | [`S-002`](docs/specs/shield/S-002-signer-cross-tenant-policy-and-recovery.md) | `0.7` |
| Forge Graph Journey and Lineage views; `ForgeLibrarian` | [`F-001`](docs/specs/forge/F-001-forge-posture-legacy-cleanup-and-lineage-views.md), [`F-101`](docs/specs/forge/F-101-forgelibrarian-docs-sync-and-drift.md) | `0.8` |
| Shield `Constitution` gate | [`S-202`](docs/specs/shield/S-202-constitution-lab-artifact-gate.md) | `0.10` |
| `WorkerSandman` ephemeral sandbox; `WorkerTestMan` | [`W-102`](docs/specs/worker/W-102-worker-sandman-ephemeral-sandbox.md), [`W-201`](docs/specs/worker/W-201-worker-testman-and-auditor.md) | `0.11` |
| Forge Review Queues | [`F-201`](docs/specs/forge/F-201-forge-worker-testman-views-and-review-queues.md) | `0.12` |

gRPC TLS and mTLS are available as opt-in transport settings (`GRPC_TLS_*`, see [environment](docs/environment.md)); no deployment enables them by default.

> **Where does domain business logic live?** In your own application or extension repository (for example Commerce PIM or Knowledge Base). ContextUnity provides the cognitive, durable, and security substrate, not a monolith that absorbs your business domain.

---

## Core Design Principles

1. **Inversion of Control (Federated Execution):** ContextUnity never asks for your application database DSN or credentials. Agents emit typed intents; your application executes `@federated_tool` handlers inside its own perimeter over authenticated bidirectional gRPC streams ([ADR-0001](docs/adr/0001-agentic-swarm-ecosystem.md), [ADR-0003](docs/adr/0003-inversion-of-control-federated-execution.md)).
2. **Manifest-First (`contextunity.project.yaml`):** Projects declare graphs, standalone tools, model policies, and allowed toolkits in one strictly validated YAML file ([ADR-0002](docs/adr/0002-manifest-first-architecture.md), [ADR-0021](docs/adr/0021-manifest-v1alpha10-standalone-tools-and-direct-execution.md)).
3. **Graph-First, Vector-Fallback Memory:** `ContextBrain` traverses `scope_path`, explicit `CellEdges`, Engrams, and lexical search first, and uses vector search as a bounded fallback. `BrainSynapse` tracks Q-values and separates agent faults from infrastructure faults ([ADR-0011](docs/adr/0011-graph-first-vector-fallback.md), [ADR-0018](docs/adr/0018-execution-evidence-and-memory-formation.md)).
4. **Zero-Trust Capability Attenuation:** No agent holds ambient privileges. `ContextRouter` attenuates `ContextToken` permissions per graph node from the project manifest; gRPC interceptors and PostgreSQL Row-Level Security (RLS) enforce tenant and project isolation ([ADR-0017](docs/adr/0017-auth-runtime-postures-and-signed-project-binding.md)).
5. **Pass-by-Reference:** Inter-service calls pass lightweight identifiers rather than raw prompts ([ADR-0004](docs/adr/0004-flat-memory-as-medium.md)). Encrypted external object offload is accepted in [ADR-0015](docs/adr/0015-encrypted-external-object-offload.md) and planned in [`S-101`](docs/specs/shield/S-101-effect-authorization-and-encrypted-offload.md) (`0.10`).
6. **Graceful Degradation (`PATH L` ↔ `PATH T`):** The same manifest, SDK methods, and payloads run locally and on servers ([ADR-0016](docs/adr/0016-bounded-graph-run-and-durable-goal-workflow.md), [local/prod parity](docs/architecture/local-prod-parity.md)):

| Layer | Local (`PATH L`) | Server (`PATH T`) |
| :--- | :--- | :--- |
| **Memory (`ContextBrain`)** | SQLite + optional `sqlite-vec` | PostgreSQL + `pgvector` + RLS |
| **Execution (`ContextWorker`)** | Huey engine (`worker_engine: huey`) | Temporal server |
| **Service discovery** | Loopback ports | Redis + gRPC |
| **Security (`ContextShield`)** | No Shield: HMAC tokens derived from `CU_PLATFORM_SECRET` | External Shield service issuing session tokens; optional gRPC TLS |

---

## Quickstart

**Prerequisites:** Git, Python **3.13** (`requires-python = "==3.13.*"`), and [uv](https://docs.astral.sh/uv/). The repository ships a [`.mise.toml`](.mise.toml); if you use [mise](https://mise.jdx.dev/), `mise install` provides Python 3.13 and uv. mise is optional.

```bash
# 1. Clone and install all workspace packages
git clone https://github.com/ContextUnity/contextunity.git
cd contextunity
uv sync --all-packages

# 2. Write ~/.contextunity/contextunity.yml, merge CU_CONFIG_DIR, DEV_MODE and a
#    generated CU_PLATFORM_SECRET into ./.env, and store a local operator credential
uv run contextunity local init

# 3. Start the local platform in the foreground (Ctrl+C stops it)
uv run contextunity local up
```

`contextunity local up` runs ContextRouter (`:50050`), ContextBrain (`:50051`), and ContextWorker (`:50052`) in one supervisor process, and starts ContextForge (`http://localhost:8300`) when `contextunity-forge` is installed. It does not start ContextShield: Shield is an external service, disabled by default in `contextunity.yml` (`shield.enabled: false`). Check the platform with `uv run contextunity status`. Set `CU_CONFIG_DIR` before `local init` to use another configuration directory; [environment](docs/environment.md) lists every variable and port.

### Connecting a Project (`contextunity.project.yaml`)

```yaml
apiVersion: "contextunity/v1alpha10"
kind: "ContextUnityProject"
project:
  id: "my-app"
  name: "My App"
services:
  router:
    enabled: true
  brain:
    enabled: true
router:
  default_graph: "assistant"
  config:
    models:
      llm:
        default: "openai/gpt-5-mini"
        secret_ref: "OPENAI_API_KEY"
  graph:
    assistant:
      nodes:
        - name: "responder"
          type: "agent"
          tools:
            - "federated:lookup_sku"
      edges:
        - from_node: "__start__"
          to_node: "responder"
        - from_node: "responder"
          to_node: "__end__"
```

Validate it with `uv run contextunity router validate --manifest contextunity.project.yaml`. Your application connects through the SDK, registers `@federated_tool` handlers over a BiDi stream, and never exposes internal database credentials to the mesh. The full schema lives in [manifest-specification.md](docs/architecture/manifest-specification.md).

---

## Roadmap

ContextUnity ships as dependency-ordered lockstep minor releases (`0.6 → 0.14`, then `0.15+` research tracks). Read [docs/roadmap.md](docs/roadmap.md) for the release plan and [`docs/specs/`](docs/specs/README.md) for executable domain contracts, or run `acdd roadmap --group-by release` for the live dependency graph.

---

## Repository Map

This repository holds the platform. Related repositories are checked out as siblings:

| Repository | Contents |
| :--- | :--- |
| `contextunity` (this repository) | Core, CLI, and Django packages; Router, Brain, Worker, Shield, and Forge services; protobufs; infrastructure; platform docs and milestones; the [contextunity.com](https://contextunity.com) site in [`website/`](website/AGENTS.md). |
| `contextunity-acdd` | ACDD spec, code-map, lint, and verification engine (Rust; MCP + CLI) used to plan and gate work here. |
| `contextunity-ext-commerce` | Commerce extension: PIM, channel sync, and matcher (`EC-*` milestones). |
| `contextunity-ext-kb` | Knowledge Base extension (`BS-*` milestones). |
| `projects/` | Consumer applications built on the platform. They depend on platform packages and are not part of the platform. |

Extensions resolve `contextunity-core` (and Commerce also `contextunity-django`) as editable path dependencies on a sibling `../contextunity` checkout, so clone this repository next to them:

```text
workspace/
├── contextunity/
├── contextunity-ext-commerce/
└── contextunity-ext-kb/
```

---

## Where the Documentation Lives

| Resource | Location | What You'll Find |
| :--- | :--- | :--- |
| **Documentation Website** | [contextunity.com/docs](https://contextunity.com/docs/) | Searchable guides, Manifesto, service deep dives, and synced architecture docs. |
| **Documentation Hub** | [`docs/README.md`](docs/README.md) | Reader-ordered index: start, operate, extend, reference, decisions. |
| **Architecture & Contracts** | [`docs/architecture/`](docs/architecture/index.md) | Service boundaries, `ContextUnit` protocol, `L0–L4` type boundaries, security model, local/prod parity. |
| **ADRs** | [`docs/adr/`](docs/adr/index.md) | Accepted Architecture Decision Records (`ADR-0001` through `ADR-0023`). |
| **Environment & Ports** | [`docs/environment.md`](docs/environment.md) | Environment variables, defaults, and ports per service. |
| **Runbooks** | [`docs/runbooks/`](docs/runbooks/README.md) | Operational procedures per service. |
| **Specs, Audits & Backlog** | [`docs/specs/`](docs/specs/README.md) · [`docs/specs/audit/`](docs/specs/audit/README.md) · [`docs/specs/backlog/`](docs/specs/backlog/) | Executable domain contracts, structured audits, and `0.15+` backlog specs. |
| **Testing & Quality Gates** | [`TESTS.md`](TESTS.md) · [`docs/testing/independent-review.md`](docs/testing/independent-review.md) | Test taxonomy, markers, in-process vs live suites, and review criteria. |
| **Release & Lockstep Versioning** | [`docs/development/release.md`](docs/development/release.md) | Lockstep `v0.X.Y` release process across all workspace packages. |
| **ACDD Engine** | [acdd.contextunity.com](https://acdd.contextunity.com) | The spec, code-map, and verification workflow used in this repository. |

---

## Contributing & Community

We welcome contributors — whether you are fixing a bug, improving docs, adding a model or channel adapter, or tackling a specification in [`docs/specs/`](docs/specs/README.md).

### Development Workflow & Quality Bar

1. **Fork, install the workspace, and install Git hooks:**
   ```bash
   uv sync --all-packages
   ./scripts/install-hooks.sh
   ```
2. **Run local quality gates before opening a PR:**
   ```bash
   # Lint and strict typing (0 errors required)
   uv run ruff check packages/ services/ scripts/ tests/
   uv run basedpyright --level error

   # Changed-owner lightweight test suite (same gate as the pre-push hook)
   python3 scripts/test_gate.py pre-push

   # Regenerate protobuf stubs after editing packages/core/protos/
   (cd packages/core && bash compile_protos.sh)
   ```
3. **Run ACDD architecture and documentation checks:** ContextUnity uses [ACDD](https://github.com/ContextUnity/contextunity-acdd) (`.acdd/lint/zones.yaml`, `.acdd/lint/rules.yaml`) to enforce module isolation, AST security guards, and doc-to-code symbol integrity:
   ```bash
   acdd validate && acdd docs check && acdd lint --categories arch,docs
   ```
4. **Follow repository contracts:**
   - Shared JSON/gRPC contracts live in `contextunity.core` ([type-boundaries.md](docs/architecture/type-boundaries.md)).
   - Never bypass tenant/project isolation or add silent `except Exception` swallows ([delivery-readiness.md](docs/architecture/delivery-readiness.md)).
   - Add focused regression tests for both happy and fail-closed paths ([TESTS.md](TESTS.md)).
   - AI-assisted contributors follow [`AGENTS.md`](AGENTS.md) for the ACDD workflow, gates, and agent process, and [`docs/AGENTS.md`](docs/AGENTS.md) for documentation rules.

### Issues, Ideas & Security

- **Bugs & Feature Requests:** Open a ticket on [GitHub Issues](https://github.com/ContextUnity/contextunity/issues).
- **Roadmap & Architecture Discussions:** Check [`docs/roadmap.md`](docs/roadmap.md) and [`docs/adr/`](docs/adr/index.md) before proposing large structural changes.
- **Security Vulnerabilities:** Report security issues privately through GitHub Security Advisories rather than in public issues.

---

## License

Licensed under the **Apache License 2.0** — see [LICENSE](LICENSE) for full terms.
