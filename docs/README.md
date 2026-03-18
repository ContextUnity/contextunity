# ContextUnity Documentation

## Where documentation lives

| What | Where |
|------|--------|
| **Unified docs site** | `docs/website/` — Astro Starlight, deploy to docs.contextunity.com |
| **Root markdown** | `docs/*.md` — architecture, deployment, projects, DOCS_INDEX |
| **Plans** | `plans/` — implementation plans; `plans/readme.md` for overview |
| **Service fulldocs** | `services/<name>/<name>-fulldoc.md` — canonical service reference |
| **Quick index** | `docs/DOCS_INDEX.md` — find docs by topic |

## Canonical Status Tracking

- Plans overview: `plans/readme.md`
- Consolidated architecture docs:
  - `docs/architecture.md` — service mesh, protocols, design principles
  - `docs/deployment.md` — local startup, endpoints, infrastructure
  - `docs/projects.md` — project integration, manifest-driven SDK, conventions
  - `docs/website/` — unified docs site (Security, ContextToken, etc. under `core/`)

## Documentation Sites

### 🌐 Live Sites

- **[contextcore.dev](https://contextcore.dev)** — The Kernel: Core types, protocols, and shared libraries
- **[contextbrain.dev](https://contextbrain.dev)** — Smart Memory: Vector storage, RAG pipelines, and knowledge graphs
- **[contextrouter.dev](https://contextrouter.dev)** — The Gateway: AI Gateway and agent orchestration framework
- **[contextcommerce.dev](https://contextcommerce.dev)** — The Platform: Django-based e-commerce with AI agents
- **[contextworker.dev](https://contextworker.dev)** — The Executor: Temporal-based workflow engine

### 📦 Unified Docs Site

A single Astro Starlight site at `docs/website/` with content organized by topic:

```
docs/website/
├── src/content/docs/
│   ├── core/       # Security, SDK, configuration, permissions
│   ├── router/     # Agents, tools, dispatcher, cortex
│   ├── brain/      # Knowledge, memory, RAG
│   ├── commerce/   # Enrichment, matcher, gardener
│   ├── worker/     # Workflows, schedules
│   ├── projects/   # Project integration
│   └── ...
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
