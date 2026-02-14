# ContextRouter Documentation

Official documentation site for **ContextRouter** — the AI Gateway and Agent Orchestration layer of ContextUnity.
Live at [contextrouter.dev](https://contextrouter.dev).

Built with [Astro Starlight](https://starlight.astro.build/).

## What ContextRouter Does

- **Agent Orchestration** — LangGraph state machines for complex workflows
- **LLM Routing** — Intelligent provider selection with fallback (OpenAI, Anthropic, Vertex AI, Groq, local)
- **RAG Pipeline** — Retrieval-Augmented Generation with Brain as backend
- **Plugin System** — Manifest-based plugins with capability-gated access
- **Protocol Adapters** — Telegram, AG-UI, A2A event formats
- **Tool Integration** — Brain (search) and Commerce (products) as LLM tools

## Local Development

```bash
# Install dependencies
pnpm install

# Start development server
pnpm dev
```

Then visit `http://localhost:4321`.

## Build for Production

```bash
pnpm build
pnpm preview
```

## Project Structure

```
docs/router/
├── src/
│   └── content/
│       └── docs/           # Documentation pages (Markdown/MDX)
│           ├── index.mdx   # Homepage
│           ├── orchestration/  # Agent orchestration
│           └── ...
├── astro.config.mjs        # Astro + Starlight configuration
├── package.json
└── pnpm-lock.yaml
```

## Contributing

1. Create or edit `.md` files in `src/content/docs/`
2. Each file needs frontmatter with `title` and `description`
3. Run `pnpm dev` to preview changes

## Links

- [ContextRouter Technical Baseline](../../services/contextrouter/contextrouter-fulldoc.md)
- [Starlight Documentation](https://starlight.astro.build/)
