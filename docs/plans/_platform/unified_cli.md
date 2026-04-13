# Unified CLI — `contextunity` metapackage

**Status**: 🚧 Planned  
**Package**: `packages/cli/` → PyPI: `contextunity`  
**Command**: `contextunity`  
**Master plan**: [`_platform/high_graceful_degradation.md`](./high_graceful_degradation.md) §3.4, §6

## Goal

Single CLI that starts the ContextUnity platform locally in **one process, one port**. Internal services (Brain, Worker, Shield) are Python objects — no gRPC between them. Only Router exposes gRPC `:50050` for project connections.

## Architecture

```
contextunity up --local  (ONE process)

  Brain(SQLite) ──direct──► Router ──direct──► Worker(asyncio)
  Shield(HMAC)  ──direct──┘        │
                                   │ gRPC :50050 (one port)
                                   │
              Project A ───────────┘── Project B
              (separate process)       (separate process)
```

- **Internal**: Brain, Worker, Shield = Python objects, direct method calls
- **External**: Projects connect via standard `CU_ROUTER_GRPC_URL=localhost:50050`
- **For projects**: identical to production — same gRPC, same manifest, same `register_and_start()`

## Planned Commands

| Command | Description |
|---------|-------------|
| `contextunity up --local` | Start platform: all services in-process, Router gRPC on :50050 |
| `contextunity up --local --only brain,router` | Start specific services |
| `contextunity up --local --mcp` | Also start MCP server |
| `contextunity stop` | Graceful shutdown (via PID file) |
| `contextunity status` | gRPC health check of all services |
| `contextunity run <manifest...>` | Start platform + register manifests |
| `contextunity run --discover <dir>` | Find & register all manifests in directory |
| `contextunity run <manifest> --interactive` | Start platform + graph + chat REPL |
| `contextunity run --interactive` | Start platform + default graph chat (future) |
| `contextunity mcp --stdio` | MCP server for dev agents (Brain only, no Router) |
| `contextunity brain export` | Export local SQLite → production PostgreSQL |
| `contextunity brain import-mempalace` | One-time MemPalace migration |
| `contextunity brain stats` | Memory statistics |
| `contextunity connect <project>` | Register manifest with running Router |
| `contextunity init` | Scaffold new project |
| `contextunity config` | Show resolved configuration |
| `contextunity version` | Show component versions |

## Implementation Details

See [`_platform/high_graceful_degradation.md`](./high_graceful_degradation.md):
- §3.4 — `LocalSupervisor` (one process, one port, in-process services)
- §3.5 — `derive_local_secret()` (zero-config HMAC from machine-id)
- §4 — Unified Platform MCP Server
- §6 — CLI Entry Point
- Phase 2 — Service backend abstractions (InProcessBrainClient, AsyncioEngine, etc.)
- Phase 3 — LocalSupervisor implementation
- Phase 5 — CLI metapackage

## Key Design Decisions

1. **In-process services, gRPC only for projects** — Brain, Worker, Shield are Python objects in the same process as Router. Only Router gRPC `:50050` is exposed. No serialization overhead between services.
2. **HMAC always on** — `derive_local_secret()` from `/etc/machine-id`. No "skip validation" option. Production uses explicit `CU_PROJECT_SECRET` from vault.
3. **Multiple manifests** — `contextunity run` accepts N manifest files or `--discover` for directory scan. All registered on the same local Router.
4. **`--interactive`** — with manifest: chat REPL for that graph. Without manifest: default graph from Graph Compiler (future, ties to Autonomous Graph Generation Phase 7 — meta-planner creates agents per task).
5. **Typer + Rich** — consistent with `contextrouter` CLI.
6. **Config from environment** — same `SharedConfig` / `.env.services` mechanism.

## Dependencies

```toml
dependencies = [
    "contextunity-core",    # always
    "contextunity-brain",   # Brain service (in-process)
    "contextunity-router",  # Router gRPC server  
    "contextunity-worker",  # Worker (asyncio backend)
    "typer>=0.12.0",
    "rich>=13.7.0",
]

[project.optional-dependencies]
full = ["contextunity-shield", "contextunity-zero"]
nano = ["sqlite-vec", "sentence-transformers", "fastmcp"]
```
