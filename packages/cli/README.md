# ContextUnity CLI

> **`pip install contextunity`** — unified local development for the ContextUnity service mesh.

## What is this?

A metapackage that bundles **Brain**, **Router**, and **Worker** behind a single CLI command. Instead of starting each service separately, run:

```bash
contextunity up          # Start Brain + Router + Worker (in-process)
contextunity status      # Check service health
contextunity stop        # Graceful shutdown
```

## Why?

For local development, you don't need separate gRPC servers running as daemons. The CLI starts all services **in-process**, sharing a single Python runtime. This means:

- **One command** instead of three terminal tabs
- **Faster startup** — no gRPC overhead for local calls
- **Simpler debugging** — single process, single log stream
- **Lower memory** — shared interpreter and dependencies

## When NOT to use this

- **Production** — use systemd/Docker with individual services
- **Multi-machine** — services need separate hosts with gRPC
- **CI/CD** — use individual service packages

## Installation

```bash
pip install contextunity
# or
uv add contextunity
```

This pulls in: `contextunity-core`, `contextunity-brain`, `contextunity-router`, `contextunity-worker`.

## Status

🚧 **Planned** — see `plans/cli/unified_cli.md` for the implementation roadmap.
