# ContextWorkshop — Agent Instructions

Developer Experience (DX) Platform: project scaffolding, MCP-based dev tools, documentation ingestion, CI/CD pipeline generation, and code compilation.

**Status**: Active — MCP server and compiler implemented, deployment generation in progress.

## Entry & Execution
- **Workspace**: `services/workshop/`
- **Run**: `uv run python -m contextunity.workshop`
- **Tests**: `uv run --package contextunity-workshop pytest`
- **Lint**: `uv run ruff check .`

## Code Standards
You MUST adhere to [Code Standards](../../.agents/skills/code-quality/SKILL.md): 400-line limit, Pydantic strictness, `mise` sync, Ruff compliance.

## Architecture

```
src/contextunity/workshop/
├── __main__.py              # Entrypoint
├── cli.py                   # CLI commands (Typer)
├── config.py                # WorkshopConfig (Pydantic settings)
│
├── mcp/                     # MCP diagnostic & dev tools
│   ├── server.py            # FastMCP server
│   └── tools/
│       ├── devtools.py      # Developer tooling
│       ├── ingestion.py     # Documentation ingestion
│       ├── docs.py          # Docs generation tools
│       └── schemas.py       # Tool schemas
│
├── compiler/                # Code generation
│   ├── parser.py            # Template/manifest parsing
│   └── codegen.py           # Code generation engine
│
└── cicd/gcloud/             # CI/CD templates (GCloud)
```

## Strict Boundaries
- **DX ONLY**: Workshop provides scaffolding, tooling, and templates. NO business logic.
- **ContextUnit Protocol**: All gRPC communication uses `ContextUnit` envelope.
- **Config-First**: Use `WorkshopConfig`. No direct `os.environ`.

## Golden Paths

### Adding an MCP Tool
1. Create tool function in `mcp/tools/` with `@mcp.tool()` decorator
2. Import and register in `mcp/server.py`
3. Add tests in `tests/test_mcp.py`

### Adding a CI/CD Template
1. Create template in `cicd/<platform>/`
2. Update compiler to reference new template
3. Document in README.md

## Further Reading
- [Astro Docs: Workshop Roadmap](../../docs/website/src/content/docs/roadmap/workshop.md)
- [Workshop Operations Skill](../../.agents/skills/contextunity-workshop-internals/SKILL.md)
- [Deploy Operations Skill](../../.agents/skills/manage-deployments/SKILL.md)
