---
title: ContextUnity CLI architecture
doc_type: architecture
---

# ContextUnity CLI architecture

The `contextunity` package is the operator entrypoint for configuration,
authentication, local services, Router, tenants, agents, and memory commands.
Commands live under
`packages/cli/src/contextunity/cli/commands/`; local process orchestration
lives under `packages/cli/src/contextunity/cli/local/`.

## Configuration

The CLI reads `contextunity.yml` through
`packages/cli/src/contextunity/cli/config.py`. Environment variables are
runtime overrides. Configuration parsing does not probe service endpoints.

| Component | Local default |
|---|---|
| Router gRPC | `127.0.0.1:50050` |
| Brain gRPC | `127.0.0.1:50051` |
| Worker gRPC | `127.0.0.1:50052` |
| Forge dashboard | `127.0.0.1:8300` |

## Local lifecycle

`contextunity local up` starts the configured local platform services,
including Forge when installed. `contextunity tui` attaches the local
operations view. `LocalSupervisor` owns only the services and process groups
it starts; it preserves externally started services on shutdown.

> [!IMPORTANT]
> Invariant: Local shutdown stops only process groups owned by that
> `LocalSupervisor`; it does not stop externally started services.

Use `contextunity status` to inspect configured-service reachability. Use
each command's `--help` output as the argument authority.
