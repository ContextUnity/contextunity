# ContextUnity Projects

updated: 2026-02-14
status: active

## Model

ContextUnity separates **shared services** (the platform) from **projects** (domain applications).

- Shared services (Brain, Router, Worker, Commerce) provide the common AI runtime
- Projects live in `cu-projects/` outside the monorepo
- Projects integrate via gRPC SDK endpoints — never import service internals directly
- Each project can use shared or dedicated infrastructure (e.g., isolated Brain for medical data)

## Project Integration

### Environment Variables

```bash
# Standard endpoints (set in project .env)
CONTEXT_BRAIN_URL=localhost:50051
CONTEXT_ROUTER_URL=localhost:50050
CONTEXT_WORKER_URL=localhost:50052
```

### SDK Client (Recommended)

```python
from contextcore.sdk import BrainClient

async with BrainClient() as client:
    results = await client.search_memory("query", limit=5)
```

### Direct gRPC (Advanced)

```python
import grpc
from contextcore import brain_pb2, brain_pb2_grpc

channel = grpc.aio.insecure_channel("localhost:50051")
stub = brain_pb2_grpc.BrainServiceStub(channel)
```

## Standard Service Ports

| Service | Port | Protocol |
|---------|------|----------|
| Brain | 50051 | gRPC |
| Router | 50050 | gRPC |
| Worker | 50052 | gRPC |

## Active Projects

| Project | Location | Description |
|---------|----------|-------------|
| Traverse | `cu-projects/traverse/` | E-commerce platform with AI-powered harvester |
| NSZU | `cu-projects/nszu/` | Medical report analysis (strict PII isolation) |
| Pink Pony | `cu-projects/pinkpony/` | AI news agency |

## Project Structure Convention

```
cu-projects/<name>/
├── AGENTS.md          # Agent guidelines
├── .agent/skills/     # Project-specific skills
├── src/               # Application code
├── docs/              # Project documentation
├── deploy/            # Deployment configs
├── .env               # Environment (gitignored)
├── example.env        # Template
└── pyproject.toml     # Dependencies (contextcore as dep)
```

## Special Deployments

- **Data-sensitive projects** (e.g., medical/NSZU) may run isolated Brain instances
  with separate databases to enforce PII boundaries
- **Multi-tenant projects** use `TENANT_ID` for data isolation within shared services
- **Project-specific Temporal workflows** are registered via Worker's agent registry

## References

- Architecture: `docs/architecture.md`
- Deployment: `docs/deployment.md`
- New project guide: `.agent/skills/new_project/SKILL.md`
- Plans: `plans/readme.md`
