# ContextUnity Plans

This directory contains all plans for all ContextUnity components.

## Plan Organization

```
plans/
├── commerce/       # ContextCommerce e-commerce platform
├── router/         # ContextRouter AI gateway
│   ├── core/       # Core functionality (Postgres migration, Voice, etc.)
│   ├── pro/        # Enterprise/Pro features (Memory, Plugins, etc.)
│   └── security/   # Security hardening
├── brain/          # ContextBrain RAG engine
├── studio/         # ContextStudio IDE
├── shield/         # ContextShield security layer
├── zero/           # ContextZero privacy/persona services
├── view/           # ContextView frontend SDK
└── net/            # ContextNet networking layer
```

## Naming Convention

**Complexity-based prefixes (MANDATORY):**
- `low-** - Low complexity, quick implementation, low risk
- `mid-** - Medium complexity, requires planning, moderate risk
- `high-** - High complexity, major changes, high risk/impact

**Examples:**
- `low-gcs-fuse-assets.md` - Low complexity GCS FUSE setup
- `mid-multi-provider-models-fallback.md` - Medium complexity multi-provider layer
- `high-postgres-pgvector-knowledge-store.md` - High complexity Postgres migration

## Plan States

- **ACTIVE** - Currently being worked on
- **READY** - Ready for implementation
- **DONE** - Completed implementation (moved to `done/` subdirectories)
- **DEFERRED** - Future consideration
- **OBSOLETE** - No longer relevant (can be deleted)

## Related Documentation

See `/home/oleksii/Projects/contextrouter-plan/CONTEXT.md` for:
- Safety rules (MANDATORY)
- Plan creation guidelines
- Plan quality standards
- File operation protocols
- Emergency recovery procedures

See `/home/oleksii/Projects/contextrouter-plan/ROADMAP.md` for:
- Executive summary
- Implementation roadmap (Phases 1-5)
- Cross-cutting concerns
- Dependencies and prerequisites

## Component-Specific Plans

### ContextCommerce (commerce/)
The e-commerce platform with Django/Oscar admin interface.

**Plans:**
- admin-copilot-interace.md - AI-powered admin copilot
- horoshop-api-sync.md - Horoshop API integration
- mcp-apps-integration.md - MCP Apps for interactive UIs
- site-sync-architecture.md - Site sync data model
- vector-taxonomy-kb.md - Vector KB integration

### ContextRouter (router/)
The central AI gateway and orchestration layer.

**core/ Plans:**
- postgreSQL migration, Voice assistants, etc.

**pro/ Plans:**
- Memory architecture, Plugins, Enterprise features

**security/ Plans:**
- Security hardening, compliance, secrets management

### Other Components
- **brain/** - RAG engine, knowledge graphs, ingestion
- **studio/** - Visual editor, Pulumi deployment
- **shield/** - Security validation, threat detection
- **zero/** - Privacy, persona injection, voice morphing
- **view/** - Frontend SDK, spatial visualization
- **net/** - Networking, service mesh (deferred)

## Getting Started

1. Read `CONTEXT.md` for safety rules and guidelines
2. Review `ROADMAP.md` for implementation phases
3. Check component-specific README files for detailed plans
4. Start with **core** plans before **pro** or **security** features

## Contributing

When creating new plans:
1. Follow naming convention (low/mid/high prefix)
2. Include clear problem statement and solution
3. Add success criteria and risk assessment
4. Link to dependencies and related plans
5. Mark as DONE when complete and move to done/