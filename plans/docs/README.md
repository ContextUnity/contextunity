# Documentation Sites Plan

## Overview

Цей план перелічує всі сайти документації, які потрібно створити для компонентів ContextUnity (окрім core).

## Background

`contextrouter-docs` переїде в `cu/docs/contextrouter` з поточного місця.

## Documentation Sites Required

### 1. ContexRouter (contextrouter.dev)
**Current location:** `/home/oleksii/Projects/contextrouter-docs`
**Target location:** `cu/docs/contextrouter`

**Content:**
- Architecture overview
- API documentation (REST, SSE)
- Bisquit protocol specification
- Agent graph documentation
- Provider integration guides
- Security guides
- Configuration reference
- Development setup
- Deployment guides
- Troubleshooting

**Tech Stack:** Nuxt 3 + Astro (currently)

### 2. ContextRouter Integration APIs
**Sub-site of:** ContexRouter or separate integration docs

**Content:**
- Provider API contracts (Postgres, Vertex, etc.)
- Tool system documentation
- MCP Apps integration
- SSE event schemas
- WebSocket protocols
- Authentication & authorization
- Rate limiting
- Error handling conventions

### 3. ContextCommerce Documentation
**URL:** TBD (contextcommerce.dev или subdomain)

**Content:**
- Architecture overview
- Admin Copilot UI documentation
- Horoshop API integration guide
- MCP Apps for ContextCommerce
- Site synchronization architecture
- Vector knowledge base integration
- Harvester module reference
- Product matching algorithms
- Agent workflows (content completion)
- Permission model (CATALOG_PATCH_*, HOROSHOP_*)
- Installation & setup
- Configuration reference

### 4. ContextBrain Documentation
**URL:** contextbrain.dev

**Content:**
- Architecture overview
- RAG pipeline documentation
- Knowledge graph (Cognee) integration
- Vector storage (LanceDB/Qdrant)
- Ingestion pipelines
- GraphRAG implementation
- Spatial indexing
- Knowledge base schemas
- API documentation
- Development guide

### 5. ContextStudio Documentation
**URL:** contextstudio.dev

**Content:**
- Visual editor usage
- React Flow graph builder
- Pulumi integration
- Deployment workflows
- Evaluation/Ragas integration
- Configuration management
- Agent design patterns
- Plugin development
- User guide

### 6. ContextShield Documentation
**URL:** contextshield.dev

**Content:**
- Architecture overview
- Security validation pipeline
- PII detection (Microsoft Presidio)
- Prompt injection prevention
- Jailbreak detection
- Performance optimization (Rust/PyO3)
- Configuration rules
- Telemetry (OpenTelemetry)
- API documentation
- Deployment guide

### 7. ContextZero Documentation
**URL:** contextzero.dev

**Content:**
- Architecture overview
- Privacy proxy features
- Persona injection system
- Voice morphing (DSP filters)
- Encryption (AES-256 RAM keys)
- Go proxy implementation
- Configuration
- API documentation
- Security best practices

### 8. ContextView Documentation
**URL:** contextview.dev

**Content:**
- Architecture overview
- Nuxt 3 + Pinia integration
- TresJS for 3D rendering
- Voice Activity Detection (Silero VAD)
- Spatial visualization
- WebSocket protocols (AG-UI)
- Component library
- Theming guide
- API documentation
- Development guide

## Documentation Standards

### Format Requirements
- Markdown (MDX for docs sites)
- Code examples in Python/TypeScript where applicable
- Architecture diagrams (Mermaid preferred)
- API documentation with examples
- Step-by-step guides for complex tasks

### Structure per Site

```
docs/<component>/
├── README.md          # Overview
├── architecture.md    # Deep architecture
├── api/               # API documentation
├── guides/            # User guides
├── reference/         # Reference docs
├── development/       # Development setup
├── deployment/        # Deployment guides
└── troubleshooting/   # FAQ/debugging
```

### Localization
- Primary language: English
- Support Ukrainian (UA) for ContextCommerce
- Add i18n support in Nuxt/Astro sites

## Migration Plan for ConextRouter Docs

### Current State
- Location: `/home/oleksii/Projects/contextrouter-docs`
- Framework: Not documented (likely Astro based on structure)

### Migration Steps
1. Copy contents from `contextrouter-docs/src/content/docs/` to `cu/docs/contextrouter/content/`
2. Update internal links and references
3. Update configuration files (astro.config.mjs)
4. Update README in new location
5. Update any deployment configurations
6. Test build and deploy

**Note:** Actual file migration will be done manually by user - this just documents the plan.

## Documentation Site Technology

### Recommended Stack
- **Astro 5.x** - Static site generation with MDX support
- **Starlight** - Astro documentation theme (or build custom)
- **Mermaid** - For architecture diagrams
- **Prism.js** or **Shiki** - Syntax highlighting
- **Vite** - Build tool (via Astro)

### Alternative Options
- Nuxt 3 with `@nuxt/content` module
- Docusaurus (React-based)
- VitePress (Vue-based)

## Next Steps

1. **Priority 1**: Migrate contextrouter-docs to cu/docs/contextrouter
2. **Priority 2**: Create skeleton for ContextCommerce docs
3. **Priority 3**: Create skeletons for other component docs
4. **Priority 4**: Fill in content for all docs sites
5. **Priority 5**: Set up deployment automation

## Linking Strategy

### Cross-Component Links
- Use relative links where possible
- Externalize cross-component references using full URLs
- Maintain link consistency across migrations
- Document all external link dependencies in each README

### Version Control
- Use branch-per-version strategy
- Maintain "latest" branch for cutting-edge docs
- Add version selector UI for users

## Definition of Done

- [ ] contextrouter-docs moved to cu/docs/contextrouter
- [ ] Skeleton docs created for all 8 components
- [ ] Documentation standards document completed
- [ ] Deployment strategy defined
- [ ] Cross-linking strategy implemented
- [ ] Versioning strategy defined
- [ ] Localization framework set up (EN + UA support)