# ContextWorkshop

**Developer Experience (DX) Platform** for ContextUnity — project scaffolding, CI/CD templates, deployment automation, and Open-Source local PKI.

> Part of the [ContextUnity](https://contextunity.dev) service mesh.

## Capabilities

ContextWorkshop acts as the developer control plane (DX) for managing ContextUnity integrations. It replaces the old "Runtime Pushing" pattern with a **Dynamic Push Architecture** orientation.

- **Project Scaffolding (`new`)** — Auto-generates `contextunity.project.yaml`, base prompts, and Docker Compose configurations for new integrations.
- **Local PKI / Token Authority (`mint`)** — Acts as the Open-Source analog to `ContextShield`, generating HMAC-signed tokens for local development and testing. (Note: The core functionality is maintained in `contextunity.core.cli.mint`).
- **Visual Builder Integration** — Handles exporting visually configured routing graphs and tools back to version-controlled `.yaml` manifests.
- **CI/CD Deployment** — Generates Ansible playbooks and deployment templates for remote execution of client projects.

## Structure

```
ContextWorkshop/
├── cicd/           # CI/CD pipeline templates
├── src/contextunity/workshop/  # CLI logic, template scaffolding, generator
└── pyproject.toml
```

## Ecosystem

| Service | Role |
|---|---|
| [ContextCore](https://contextcore.dev) | Shared kernel — types, protocols, contracts |
| [ContextBrain](https://contextbrain.dev) | Semantic memory — knowledge & vector storage |
| [ContextRouter](https://contextrouter.dev) | Agent orchestration — LangGraph + plugins |
| [ContextWorker](https://contextworker.dev) | Durable workflows — Temporal infrastructure |
| **ContextWorkshop** | CI/CD toolkit ← *you are here* |

## Development

From monorepo root:

```bash
uv run basedpyright services/workshop/src/contextunity/workshop --warnings
uv run --package contextunity-workshop pytest services/workshop/tests -q
```

See [website docs](https://cu.core.dev/roadmap/workshop/) and `services/workshop/AGENTS.md`.

## License

Apache License 2.0
