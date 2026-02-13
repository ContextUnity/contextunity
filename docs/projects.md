# contextunity projects configuration

updated: 2026-02-13
status: active

## model

- shared services (brain/router/worker) provide the common runtime
- projects can use shared or project-specific infrastructure depending on requirements
- project integration uses gRPC endpoints via `CONTEXT_*_URL`

## default variables

```bash
CONTEXT_BRAIN_URL=localhost:50051
CONTEXT_ROUTER_URL=localhost:50050
CONTEXT_WORKER_URL=localhost:50052
```

## service ports

- brain: `50051`
- router: `50050`
- worker: `50052`

## special deployments

- dedicated data-sensitive deployments (for example medical domains) may run isolated brain/storage instances

## references

- deployment commands: `docs/deployment.md`
- architecture principles: `docs/architecture.md`
