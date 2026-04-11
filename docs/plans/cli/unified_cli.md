# Unified CLI — `contextunity` metapackage

**Status**: 🚧 Planned  
**Package**: `packages/cli/` → PyPI: `contextunity`  
**Command**: `contextunity`

## Goal

Replace the shell-based `start_contextunity_services.sh` with a Python-native CLI that starts Brain, Router, and Worker **in-process** for local development.

## Architecture

```
contextunity up
  └── starts in-process:
      ├── Brain   (contextunity.brain gRPC server on :50051)
      ├── Router  (contextunity.router gRPC server on :50050)
      └── Worker  (contextunity.worker gRPC server on :50052)
```

All services share a single Python process. No separate terminals needed.

## Planned Commands

| Command | Description |
|---------|-------------|
| `contextunity up` | Start all services (Brain, Router, Worker) in-process |
| `contextunity up --only brain,router` | Start specific services |
| `contextunity stop` | Graceful shutdown (via PID file or signal) |
| `contextunity status` | Check health of all services (port + gRPC health check) |
| `contextunity logs` | Tail combined log output |
| `contextunity version` | Show versions of all components |
| `contextunity config` | Show resolved configuration |

## Implementation Phases

### Phase 1: Service launcher
- [ ] `contextunity up` — start Brain, Router, Worker using `asyncio.gather`
- [ ] Graceful shutdown on SIGINT/SIGTERM
- [ ] Combined log output with service-prefixed lines (e.g., `[brain]`, `[router]`)
- [ ] PID file for `contextunity stop`

### Phase 2: Health & status
- [ ] `contextunity status` — check ports + gRPC health
- [ ] `contextunity config` — dump resolved SharedConfig

### Phase 3: Project integration
- [ ] `contextunity init` — scaffold a new project (wraps `new_project` skill)
- [ ] `contextunity connect <project>` — register a project manifest with running Router

### Phase 4: Developer experience
- [ ] `contextunity logs --follow --service brain` — filtered log streams
- [ ] `contextunity shell` — interactive Python REPL with all services imported
- [ ] Auto-detect `contextunity.project.yaml` in CWD and configure accordingly

## Key Design Decisions

1. **In-process, not subprocess** — services share interpreter = faster, lower memory, simpler debugging. For production, use systemd/Docker with individual packages.
2. **Typer + Rich** — consistent with `contextcore` and `contextrouter` CLI conventions.
3. **No new abstractions** — each service already has a `serve()` or equivalent entry point. CLI just orchestrates them.
4. **Config from environment** — same `SharedConfig` / `.env.services` mechanism. No CLI-specific config files.

## Dependencies

```toml
dependencies = [
    "contextunity-core",    # always
    "contextunity-brain",   # Brain gRPC server
    "contextunity-router",  # Router gRPC server  
    "contextunity-worker",  # Worker + Temporal
    "typer>=0.12.0",
    "rich>=13.7.0",
]
```

## Open Questions

- Should Shield and Zero also be included as optional deps (`pip install contextunity[shield,zero]`)?
- Should `contextunity up` also start infrastructure (PostgreSQL, Redis) via Docker if available?
- PyPI name: `contextunity` vs `contextunity-cli`? Current choice: `contextunity` (shorter, canonical).
