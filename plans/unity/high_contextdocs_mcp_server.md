# Workshop MCP — Documentation & DevTools

> **Priority**: HIGH
> **Status**: 📋 Planning
> **Created**: 2026-02-16
> **Location**: `services/contextworkshop/`
> **Affects**: All services (cross-cutting tooling)
> **Blast Radius**: Low (extends existing scaffold, no existing code modified)

## Problem

AI assistants connected via MCP (Cursor, Claude Desktop, external agents) cannot:
- Search documentation across 10 services semantically
- Run linters or tests without a terminal
- Know which docs are stale vs current

These agents have **no filesystem access** — MCP tools are their only interface.

## Decision: Workshop, not a new service

ContextWorkshop is the CI/CD & DevOps toolkit scaffold. Documentation tooling is a natural fit:
- Workshop already exists as the "toolbox" package
- MCP is a developer tool, not a runtime service
- When Workshop grows into a full service, vector search becomes internal
- Zero new infrastructure — just adding tools to an existing package

## Design: Precision over Volume

### Core principle: fulldoc-first, not "index everything"

The 8 fulldoc files (2,840 lines total) are purpose-built for AI consumption. They are the **primary knowledge source**. Astro docs (51k+ lines) are supplementary.

Priority order for indexing:
1. **Fulldocs** (8 files) — canonical technical baselines, highest weight
2. **Architecture docs** (`docs/*.md`) — ecosystem-level, high weight
3. **Rules** (`rules/*.md`) — enforced constraints, high weight
4. **Skills** (`.agent/skills/*/SKILL.md`) — operational procedures, medium weight
5. **Astro doc sites** (`docs/*/src/content/docs/**`) — published guides, normal weight

### Smart ingestion — scan, diff, update

```
refresh_docs()
    │
    ├── 1. Discover: glob known source patterns
    ├── 2. Hash: SHA-256 each file
    ├── 3. Compare: hash vs last indexed hash (stored in Brain metadata)
    ├── 4. Skip: unchanged files (fast path — most calls are no-ops)
    ├── 5. Chunk: split changed files at H2/H3 headers
    ├── 6. Validate: quality gates per chunk
    ├── 7. Upsert: push to Brain with rich metadata
    └── 8. Cleanup: remove vectors for deleted source files
```

Key: `refresh_docs()` without arguments takes < 5 seconds when nothing changed.

### Quality gates (per chunk)

| Gate | Rule | On fail |
|------|------|---------|
| Min content | > 50 chars after stripping whitespace | Skip |
| Max content | < 8000 chars | Split at paragraph boundary |
| No placeholder | Not only "TODO" / "Coming soon" / "TBD" | Skip |
| Metadata present | service, doc_type, section all set | Reject |
| Valid encoding | UTF-8, no binary | Skip |

### Staleness: hash-based, no registry

No separate database. Each indexed document stores `content_hash` in Brain metadata:

```python
metadata = {
    "source_path": "services/contextbrain/contextbrain-fulldoc.md",
    "content_hash": "sha256:a1b2c3...",
    "service": "contextbrain",
    "doc_type": "fulldoc",
    "section": "## Database Schema",
    "indexed_at": "2026-02-16T04:00:00Z",
}
```

Staleness check = `current_file_hash != stored_content_hash`. No SQLite, no extra tables.

Cleanup = search Brain by `source_path` for files that no longer exist on disk → delete those vectors.

## Architecture

### Directory structure

```
services/contextworkshop/
├── pyproject.toml                   # Add fastmcp, contextcore deps
├── src/contextworkshop/
│   ├── __init__.py
│   ├── __main__.py                  # python -m contextworkshop (MCP server)
│   ├── config.py                    # WorkshopConfig(SharedConfig)
│   ├── mcp/
│   │   ├── __init__.py
│   │   ├── server.py                # FastMCP "ContextWorkshop"
│   │   └── tools/
│   │       ├── __init__.py
│   │       ├── docs.py              # search_docs, get_doc, list_docs, doc_stats
│   │       ├── ingestion.py         # refresh_docs, check_staleness, cleanup_stale
│   │       └── devtools.py          # run_ruff, run_tests, list_services, get_structure
│   └── scanner/
│       ├── __init__.py
│       ├── sources.py               # Discover files from KNOWN_SOURCES patterns
│       ├── chunker.py               # Markdown → semantic chunks (H2/H3 split)
│       ├── quality.py               # Quality gate checks
│       └── hasher.py                # SHA-256 + git mtime
└── tests/
    ├── test_chunker.py
    ├── test_quality.py
    └── test_tools.py
```

### Storage: Brain with tenant "workshop"

```python
BRAIN_TENANT = "workshop"
BRAIN_SOURCE_TYPE = "documentation"
```

Every chunk → `Brain.Upsert()` with:
- `tenant_id = "workshop"`
- `content` = chunk text
- `source_type = "documentation"`
- `metadata` = service, doc_type, section, source_path, content_hash, indexed_at

Search → `Brain.Search()` with metadata filter on service/doc_type.

Delete stale → `Brain.Search(source_path=X)` → collect IDs → delete.

### Semantic chunking rules

```
# Document Title (H1)     → document-level metadata, not a standalone chunk
## Section (H2)            → chunk boundary
### Subsection (H3)        → chunk boundary (preserves parent H2 as context prefix)
#### Detail (H4+)          → included in parent chunk, not split

Code blocks (```)          → never split mid-block
Tables                     → never split mid-table
```

Each chunk includes a **context prefix** for precision:

```
# ContextBrain — Full Documentation > ## Database Schema > ### Core Tables

Stores embedded content with vectors.

CREATE TABLE knowledge_nodes ( ...
```

This prefix ensures vector search returns contextually anchored results, not orphaned paragraphs.

## MCP Tools (12 tools)

### 📚 Documentation (4 tools)

```python
@mcp.tool(tags={"docs", "query"})
async def search_docs(query: str, service: str | None = None,
                      doc_type: str | None = None, limit: int = 5) -> list[dict]:
    """Semantic search across all ContextUnity documentation."""

@mcp.tool(tags={"docs", "query"})
async def get_doc(source_path: str) -> dict:
    """Get full document by source path. Returns all chunks concatenated."""

@mcp.tool(tags={"docs", "query"})
async def list_docs(service: str | None = None,
                    doc_type: str | None = None) -> list[dict]:
    """List indexed documents. Returns source_path, service, doc_type, chunk_count."""

@mcp.tool(tags={"docs", "query"})
async def doc_stats() -> dict:
    """Index statistics: total docs, per-service counts, per-type counts, last refresh."""
```

### 🔄 Ingestion (3 tools)

```python
@mcp.tool(tags={"docs", "ingestion"})
async def refresh_docs(service: str | None = None, force: bool = False) -> dict:
    """Smart scan & re-index. Skips unchanged files. force=True re-indexes all."""

@mcp.tool(tags={"docs", "maintenance"})
async def check_staleness() -> list[dict]:
    """Compare indexed docs vs filesystem. Returns list of stale/missing files."""

@mcp.tool(tags={"docs", "maintenance"})
async def cleanup_stale(dry_run: bool = True) -> dict:
    """Remove vectors for deleted files. dry_run=True previews only."""
```

### 🔧 DevTools (5 tools)

```python
@mcp.tool(tags={"devtools", "action"})
async def run_ruff(service: str, fix: bool = False) -> dict:
    """Run ruff linter. Returns exit_code, stdout, error_count."""

@mcp.tool(tags={"devtools", "action"})
async def run_tests(service: str, path: str | None = None,
                    timeout: int = 120) -> dict:
    """Run pytest. Returns exit_code, summary, passed/failed/errors."""

@mcp.tool(tags={"devtools", "query"})
async def list_services() -> list[dict]:
    """List all services with: name, has_fulldoc, has_tests, has_mcp."""

@mcp.tool(tags={"devtools", "query"})
async def get_service_structure(service: str, max_depth: int = 3) -> dict:
    """Directory tree + key files for a service."""

@mcp.tool(tags={"devtools", "query"})
async def get_service_fulldoc(service: str) -> str:
    """Read the fulldoc file for a service directly (no vector search, raw text)."""
```

## Implementation Plan

### Phase 1: MCP skeleton + DevTools (Day 1)

DevTools have zero Brain dependency — they work immediately.

- [ ] **1.1** Update `pyproject.toml`: add `fastmcp`, `contextcore` deps
- [ ] **1.2** Create `__main__.py` — entry point `python -m contextworkshop`
- [ ] **1.3** Create `config.py` — `WorkshopConfig(SharedConfig)` with `CONTEXT_BRAIN_URL`, `MONOREPO_ROOT`
- [ ] **1.4** Create `mcp/server.py` — FastMCP "ContextWorkshop" with stdio + streamable-http
- [ ] **1.5** Implement `mcp/tools/devtools.py` — all 5 devtools (subprocess-based)
- [ ] **1.6** Test: `python -m contextworkshop` starts, `run_ruff("contextcore")` returns results
- [ ] **1.7** Update `.mise.toml` — add `mcp` and `mcp:sse` tasks

### Phase 2: Scanner + Chunker (Day 2)

Pure Python, no Brain dependency. Can be tested standalone.

- [ ] **2.1** Implement `scanner/sources.py` — discover files from KNOWN_SOURCES
- [ ] **2.2** Implement `scanner/chunker.py` — H2/H3 split with context prefix
- [ ] **2.3** Implement `scanner/quality.py` — 5 quality gates
- [ ] **2.4** Implement `scanner/hasher.py` — SHA-256 + file mtime
- [ ] **2.5** Write tests: `test_chunker.py`, `test_quality.py`

### Phase 3: Brain integration + Doc tools (Day 3)

- [ ] **3.1** Implement `mcp/tools/ingestion.py` — `refresh_docs`, `check_staleness`, `cleanup_stale`
  - Depends on: Brain running, Phase 2
- [ ] **3.2** Implement `mcp/tools/docs.py` — `search_docs`, `get_doc`, `list_docs`, `doc_stats`
  - Depends on: 3.1 (needs indexed data)
- [ ] **3.3** End-to-end test: `refresh_docs()` → `search_docs("gRPC method")` → relevant result
- [ ] **3.4** Test staleness: modify a fulldoc → `check_staleness()` detects it

### Phase 4: Polish (Day 4)

- [ ] **4.1** Add to MCP client config for Cursor/Claude Desktop
- [ ] **4.2** Update README.md — Workshop is now "CI/CD + MCP Toolkit"
- [ ] **4.3** Update `docs/architecture.md` — Workshop role description
- [ ] **4.4** Update plans index

## Dependencies

### Required
- `fastmcp` — MCP server framework
- `contextcore` — BrainClient SDK, SharedConfig

### Runtime
- **ContextBrain** must be running for doc tools (search, index)
- DevTools work **without Brain** (filesystem + subprocess only)

### NOT needed
- ❌ Django — no ORM
- ❌ Temporal — no workflows
- ❌ Redis — no caching
- ❌ SQLite — no local registry (Brain metadata is the registry)

## Risk Assessment

| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| Brain lacks metadata-filtered delete | Medium | High | Search by source_path → collect IDs → delete individually |
| Subprocess timeout (pytest hangs) | Low | Medium | Configurable timeout, SIGKILL on exceed |
| Workshop scope creep | Medium | Medium | Strict 12-tool limit in Phase 1. New tools = new plan |

## Config

```bash
# Required
CONTEXT_BRAIN_URL=localhost:50051

# Optional (auto-detected)
MONOREPO_ROOT=/home/oleksii/Projects/contextunity  # Default: git rev-parse --show-toplevel
MCP_PORT=8302                                        # For streamable-http mode
```

## Success Criteria

- [ ] `list_services()` returns all 10 services with correct metadata
- [ ] `run_ruff("contextbrain")` returns linting results within 5s
- [ ] `run_tests("contextcore")` returns test results within 30s
- [ ] `refresh_docs()` indexes all fulldocs + architecture docs in < 30s
- [ ] `refresh_docs()` on second run (no changes) completes in < 3s
- [ ] `search_docs("how to add gRPC method")` returns relevant Brain/Core fulldoc chunks
- [ ] `check_staleness()` detects a modified fulldoc after manual edit
- [ ] `cleanup_stale(dry_run=False)` removes vectors for deleted files
- [ ] Cursor/Claude Desktop can connect via stdio and use all tools
