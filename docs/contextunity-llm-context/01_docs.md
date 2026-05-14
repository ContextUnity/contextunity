

# ==========================================================================
# FILE: docs/architecture.md
# ==========================================================================

# ContextUnity Architecture

updated: 2026-02-14
status: active

## Core Model

ContextUnity is a modular AI service mesh built on the **Mind / Memory / Hands** metaphor:

| Metaphor | Service | Responsibility |
|----------|---------|----------------|
| **Kernel** | `contextunity.core` | Shared types, ContextUnit protocol, gRPC contracts, token primitives |
| **Mind** | `contextunity.router` | AI Gateway — LangGraph agent orchestration, multi-model routing, plugin system |
| **Memory** | `contextunity.brain` | Semantic memory — vector storage, knowledge graph, taxonomy, gRPC service |
| **Hands** | `contextunity.worker` | Durable execution — Temporal workflows, schedules, agent registry |
| **Platform** | `contextunity.commerce` | Product intelligence — Django Oscar PIM, harvester, catalog management |
| **Security** | `contextunity.shield` | AI Firewall, policy engine, compliance, audit trail, signing backends |
| **Privacy** | `contextunity.zero` | PII anonymization, persona engine, privacy proxy |
| **Dashboard** | `contextunity.view` | Admin UI, MCP server (20+ tools), agent config, observability |
| **Geo** | `contextunity.spatial` | Geospatial intelligence (planned) — `extensions/spatial/` |
| **DevOps** | `contextunity.workshop` | CI/CD pipelines, deployment automation (planned) |

## Communication

All inter-service communication uses **gRPC** with the **ContextUnit** protocol.
Capability-based access control via **ContextToken** (see `docs/website/src/content/docs/core/security-scope.md`).

```
┌──────────────┐    gRPC     ┌──────────────┐    gRPC     ┌──────────────┐
│  Router      │────────────▶│    Brain     │────────────▶│   Worker     │
│  (Mind)      │◀────────────│  (Memory)    │◀────────────│  (Hands)     │
└──────────────┘ ContextUnit └──────────────┘ ContextUnit └──────────────┘
       │                            │                            │
       ▼                            ▼                            ▼
 ┌───────────┐              ┌───────────┐              ┌───────────┐
 │  Shield   │              │ Commerce  │              │   View    │
 │(Security) │              │(Platform) │              │(Dashboard)│
 └───────────┘              └───────────┘              └───────────┘
```

## Boundaries and Principles

- **Shared services** (Brain, Router, Worker) start once and serve multiple projects
- **Tenant isolation** enforced by tenant-aware data access (schema or RLS)
- **Security checks** happen at service boundaries via ContextToken
- **Projects** integrate via gRPC SDK auto-discovery (via `REDIS_URL` / `REDIS_SECRET_KEY`), with fallback to environment overrides (`CU_BRAIN_GRPC_URL`, etc.)
- **Configuration** flows through Pydantic settings — no direct `os.environ` (enforced by cu.core-rules)
- **400-Line Code Scale** — modules exceeding 400 lines must be refactored into subpackages

## Key Protocols

### ContextUnit

Universal data envelope for all inter-service communication:

```protobuf
message ContextUnit {
  string content = 1;
  map<string, string> metadata = 2;
  string media_type = 3;
  repeated string tags = 4;
}
```

### ContextToken

Capability-based access token with signing, delegation chains, and instant revocation.
Full specification: `docs/website/src/content/docs/core/security-scope.md`.

## Configuration Stack

```
Environment Variables (highest priority)
    ↓
.env file (service root)
    ↓
TOML config (settings.toml)
    ↓
Pydantic model defaults (lowest priority)
```

Each service defines its own config model extending `SharedConfig` from contextunity.core.

## Licensing

| Component | License |
|-----------|---------|
| core, router, brain, worker | Apache 2.0 |
| shield, commerce, view, zero | Commercial |

## References

- Deployment: `docs/deployment.md`
- Documentation index: `docs/README.md`
- Core security scope: `docs/website/src/content/docs/core/security-scope.md`
- Router docs: `docs/website/src/content/docs/router/`
- Service quickstarts and agent contracts: `services/<name>/README.md` and `services/<name>/AGENTS.md`


# ==========================================================================
# FILE: docs/deployment.md
# ==========================================================================

# ContextUnity Deployment

updated: 2026-02-14
status: active

## Quick Start

Use the unified infrastructure startup script:

```bash
# Start all shared services (Brain, Router, Worker)
./infrastructure/scripts/start_contextunity_services.sh services

# Start infrastructure + project-specific services
./infrastructure/scripts/start_contextunity_services.sh infrastructure <project>

# Start everything
./infrastructure/scripts/start_contextunity_services.sh all <project>

# Check status
./infrastructure/scripts/start_contextunity_services.sh status
```

## Standard Local Endpoints

| Service | Endpoint | Protocol |
|---------|----------|----------|
| Brain | `localhost:50051` | gRPC |
| Router | `localhost:50050` | gRPC |
| Worker | `localhost:50052` | gRPC |
| Commerce | `localhost:8000` | HTTP (Django) |
| View | `localhost:8080` | HTTP (Django) |
| Temporal UI | `localhost:8233` | HTTP |

## Service Dependencies

```
PostgreSQL ──── Brain ──── Router ──── Worker
     │                        │
     │                        ├── Shield (optional)
     │                        └── Zero (optional)
     │
Redis ──── Worker / Router / Commerce
     │
Temporal ──── Worker / Commerce
```

**Minimum viable stack:** PostgreSQL + Brain + Router

## Environment Configuration

Each service reads its own `.env` via its config module (pydantic-settings or `load_dotenv`).
Project `.env` is sourced by infrastructure scripts, not by service modules directly.

See `services/<name>/.env.example` for available variables:
- `services/brain/.env.example`
- `services/router/.env.example`
- `services/worker/.env.example`
- `packages/commerce/.env.example`
- `services/shield/.env.example`
- `services/zero/.env.example`

### Systemd Credentials (Production)

In production, critical secrets can be encrypted via `systemd-creds` instead of `.env`. Services use `_read_credential()` from `cu.core.config` which checks `CREDENTIALS_DIRECTORY` first, then falls back to env vars. See `docs/website/src/content/docs/infra/systemd.md` for details.

## Infrastructure Directory

```
infrastructure/
├── scripts/
│   └── start_contextunity_services.sh   # Unified service starter
├── ansible/
│   └── roles/cu_service/                # Service deployment role
│       ├── tasks/deploy_one.yml         # Per-service deploy + credstore
│       └── templates/service.j2         # Systemd unit template
├── docker/                               # Dockerfiles per service
└── .env.example                          # Infrastructure-level env vars
```

## Production Notes

- Services must read config through their own config entrypoints (no raw `os.environ`)
- cu.view is optional and runs separately
- Shield/Zero are optional — services degrade gracefully without them
- Temporal server is required only for Worker and Commerce workflows
- Shield admin tokens enable remote policy management without `SHIELD_MASTER_KEY`
- `systemd-creds` is recommended for all production secrets

## References

- Architecture: `docs/architecture.md`
- Security scope: `docs/website/src/content/docs/core/security-scope.md`
- Documentation index: `docs/README.md`
- Plans: `docs/plans/`



# ==========================================================================
# FILE: docs/README.md
# ==========================================================================

# ContextUnity Documentation

## Where documentation lives

| What | Where |
|------|--------|
| **Unified docs site** | `docs/website/` — Astro Starlight, deploys to [contextunity.com](https://contextunity.com) |
| **Root markdown** | `docs/*.md` — Architecture, deployment |
| **Plans** | `docs/plans/` — Implementation plans |

## Canonical Status Tracking

- Consolidated architecture docs:
  - `docs/architecture.md` — service mesh, protocols, design principles
  - `docs/deployment.md` — local startup, endpoints, infrastructure
  - `docs/website/` — unified docs site (Security, ContextToken, etc.)
- Router manifest contract (local graphs, namespaced `tool_binding`, no graph-level `federated_tools`): `docs/plans/router/high_manifest_tools_contract.md`

## Documentation Sites

### 🌐 Live Site

- **[contextunity.com](https://contextunity.com)** — The Unified Documentation Site for the entire ContextUnity ecosystem:
  - **The Kernel (ContextCore)**: Core types, protocols, and shared libraries
  - **The Memory Engine (ContextBrain)**: Vector storage, RAG pipelines, and knowledge graphs
  - **The Cognitive Engine (ContextRouter)**: AI Gateway and agent orchestration framework
  - **The Platform (ContextCommerce)**: Django-based e-commerce with AI agents
  - **The Execution Engine (ContextWorker)**: Temporal-based workflow engine
  - **The Enterprise Firewall (ContextShield)**: AI policy, permissions, and security
  - **The Privacy Proxy (ContextZero)**: PII anonymization and routing
  - **The Observability Dashboard (ContextView)**: Admin UI and MCP server

### 📦 Unified Docs Site

A single Astro Starlight site at `docs/website/` with content organized by topic:

```
docs/website/
├── src/content/docs/
│   ├── concepts/   # Glossary, ContextUnit, ContextToken, gRPC Contracts
│   ├── core/       # The Kernel: SDK, discovery, configuration, permissions
│   ├── router/     # The Cognitive Engine: agents, dispatcher, bidi, cortex
│   ├── brain/      # The Memory Engine: vector store, memory, taxonomy, RAG
│   ├── worker/     # The Execution Engine: temporal workflows, schedules
│   ├── extensions/ # Application Platforms (Commerce PIM, Gardener, Matcher)
│   ├── infra/      # Infrastructure & Operations, Ansible, systemd
│   ├── projects/   # Project integration and rules
│   ├── roadmap/    # Future extensions (ContextSpatial, ContextWorkshop)
│   ├── shield.mdx  # ContextShield (Enterprise Firewall)
│   ├── zero.mdx    # ContextZero (Privacy & Anonymization)
│   └── view.mdx    # ContextView (Observability Dashboard)
├── astro.config.mjs
└── package.json
```

## Technology Stack

All documentation sites use:
- **[Astro](https://astro.build/)** - Static site generator
- **[Starlight](https://starlight.astro.build/)** - Documentation theme for Astro
- **[pnpm](https://pnpm.io/)** - Package manager
- **[Cloudflare Pages](https://pages.cloudflare.com/)** - Hosting (via wrangler.toml)

## Quick Start

### Prerequisites

- **Node.js 18+**
- **pnpm** (`npm install -g pnpm`)

### Development

```bash
cd docs/website
pnpm install
pnpm dev
```

Visit `http://localhost:4321` to view the documentation.

### Build

```bash
cd docs/website
pnpm build
pnpm preview
```

## Project Structure

Each documentation site follows this structure:

```
docs/{component}/
├── src/
│   ├── content/
│   │   └── docs/          # Documentation pages (Markdown/MDX)
│   │       ├── index.mdx  # Homepage
│   │       ├── getting-started/
│   │       ├── guides/
│   │       └── reference/
│   ├── assets/            # Images and other assets
│   └── styles/            # Custom CSS
├── public/                # Static files (CNAME, favicons, etc.)
├── astro.config.mjs       # Astro + Starlight configuration
├── package.json
├── pnpm-lock.yaml
└── wrangler.toml          # Cloudflare Pages configuration
```

## Contributing

### Adding Documentation

1. Navigate to `docs/website/`
2. Create or edit `.md` or `.mdx` files in `src/content/docs/` (e.g. `core/`, `router/`, `brain/`)
3. Each file needs frontmatter:
   ```markdown
   ---
   title: Page Title
   description: Page description for SEO
   ---
   ```
4. Run `pnpm dev` to preview changes
5. Commit and push changes

### Documentation Guidelines

- **Use Markdown** for most content
- **Use MDX** for pages that need React components
- **Follow Starlight conventions** for navigation and structure
- **Keep content focused** - each component's docs should focus on that component
- **Cross-reference** other components when relevant
- **Include code examples** with proper syntax highlighting
- **Update regularly** - keep docs in sync with code changes

### Cross-Component References

When referencing other components, use relative paths:

```markdown
See [ContextCore Logging Guide](/core/guides/logging/) for details.
```

## Deployment

### Cloudflare Pages

The docs site is configured for Cloudflare Pages deployment:

1. Connect the repository to Cloudflare Pages
2. Set build command: `pnpm build` (from `docs/website/`)
3. Set output directory: `dist`
4. Configure custom domain in `public/CNAME`

### Manual Deployment

```bash
cd docs/website
pnpm build
npx wrangler pages deploy dist
```

## Environment Variables

The site may require environment variables for build-time features. Create `.env` in `docs/website/` (gitignored):

```bash
# .env
PUBLIC_API_URL=https://api.example.com
```

## Maintenance

### Updating Dependencies

```bash
cd docs/website
pnpm update
pnpm add astro@latest @astrojs/starlight@latest
```

### Adding a New Section

Add new `.md` or `.mdx` files under `docs/website/src/content/docs/` in the appropriate subdirectory (core, router, brain, etc.). Update `astro.config.mjs` sidebar if needed.

## Links

- [ContextUnity GitHub](https://github.com/ContextUnity)
- [Astro Documentation](https://docs.astro.build/)
- [Starlight Documentation](https://starlight.astro.build/)
- [Cloudflare Pages](https://pages.cloudflare.com/)

## License

Documentation content follows the same license as the ContextUnity project.
