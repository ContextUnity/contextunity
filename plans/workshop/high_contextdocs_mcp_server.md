# Workshop MCP — Documentation, Plans & Backlog Tracker

> **Priority**: HIGH
> **Status**: 📋 Planning
> **Location**: `services/contextworkshop/`
> **Affects**: All services (cross-cutting tooling)
> **Blast Radius**: Low (stand-alone CI/CD & Agent DevOps toolkit)

## Problem

AI assistants connected via MCP (Cursor, Claude Desktop, external agents) and human developers struggle to maintain a coherent view of the ecosystem because:
- Documentation across 10 services becomes stale.
- Execution plans (`plans/`) and backlogs get disconnected from the actual source code they describe.
- Agents have no central "source of truth" to query what is currently being developed versus what is already implemented.
- There's no unified way to semantically search code rules, architecture decisions, and task lists without a terminal.

## Decision: Workshop as the "Librarian" Service

ContextWorkshop becomes an **independent DevOps / Agent-Ops service**. It acts as the intelligent librarian that works directly with ContextBrain to:
- Keep documentation in its best possible form.
- Parse, index, and continuously update development plans and backlogs.
- Link every piece of documentation or plan to the specific part of the project it affects.

## Design: Precision over Volume

### Core Indexing Strategy

Workshop does not "index everything". It indexes the canonical knowledge base of the project:
1. **Plans & Backlogs** (`plans/**/*.md`) — what is being built, status (Done/Planning/Progress), and which service it targets.
2. **Fulldocs** (e.g. `*/*-fulldoc.md`) — canonical technical baselines.
3. **Architecture & Rules** (`docs/*.md`, `rules/*.md`) — Enforced constraints and ecosystem-wide decisions.
4. **Agent Skills** (`.agent/skills/*/SKILL.md`) — operational procedures.

### Continuous Sync & Linking

```
scan_workspace()
    │
    ├── 1. Discover: glob known documentation and plan directories.
    ├── 2. Parse Plans: Extract YAML frontmatter (status, target service, dependencies).
    ├── 3. Hash & Compare: Identify changed files compared to Brain metadata.
    ├── 4. Chunk Semantically: Split Markdown at H2/H3, preserving context prefixes.
    ├── 5. Link: Attach metadata `target_service=...`, `doc_type=plan|fulldoc|rule`.
    └── 6. Upsert/Cleanup: Sync to Brain (tenant: `workshop`).
```

### Architecture

```
services/contextworkshop/
├── pyproject.toml
├── src/contextworkshop/
│   ├── __init__.py
│   ├── __main__.py                  # Workshop MCP Server
│   ├── config.py
│   ├── mcp/
│   │   ├── server.py                # FastMCP exposed via stdio / SSE
│   │   └── tools/
│   │       ├── knowledge.py         # search_docs, list_plans, get_service_backlog
│   │       ├── maintenance.py       # sync_workspace, check_drift
│   │       └── devtools.py          # run_lint, run_tests, list_services
│   └── parser/
│       ├── markdown.py              # Semantic markdown chunking
│       └── frontmatter.py           # Extracting status/metadata from plans
```

## MCP Tools (The Agent Interface)

### 📚 Knowledge & Planning

- `search_knowledge(query, service=None, doc_type=None)`: Semantic search across docs, plans, and rules.
- `list_active_plans(service=None)`: Returns a structured list of ongoing plans for a specific part of the ecosystem.
- `get_service_backlog(service)`: Retrieves the known backlog / tech debt for a service.
- `read_document(source_path)`: Pull the full text of a specific plan, fulldoc, or rule.

### 🔄 Workspace Maintenance

- `sync_workspace()`: Triggers a smart scan. Parses new/modified plans and docs, and updates Brain vectors.
- `check_documentation_drift()`: Compares actual code/services against their last published fulldocs. 

### 🔧 DevTools

- `run_ruff(service)`: Run strict linting on a target service.
- `run_pytest(service)`: Run the test suite and summarize results.
- `get_service_structure(service)`: Return the directory tree of a specific module.

## Storage: Brain Integration

All parsed knowledge is stored in ContextBrain under the `workshop` tenant.

Every chunk inserted into Brain contains rich metadata:
- `tenant_id = "workshop"`
- `source_type = "ecosystem_knowledge"`
- `metadata`:
  - `doc_type`: "plan" | "rule" | "fulldoc" | "skill"
  - `target_service`: e.g., "contextrouter"
  - `status`: (for plans) "done" | "in_progress" | "planned"
  - `source_path`: Original file path
  - `content_hash`: SHA-256 for fast staleness detection

## Success Criteria

- [ ] Workshop runs as an independent MCP service process.
- [ ] Cursor / Claude Desktop can query `list_active_plans("contextrouter")` and get an accurate list of work.
- [ ] `sync_workspace()` successfully pushes semantic chunks of all plans and fulldocs into ContextBrain.
- [ ] Agents can semantically search for architectural decisions without relying on raw `grep`.
- [ ] DevTools (ruff, pytest) execute and return clean summaries to the agent.
