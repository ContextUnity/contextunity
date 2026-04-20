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
