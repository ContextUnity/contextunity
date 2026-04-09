# cu.workshop

**Developer Experience (DX) Platform** for ContextUnity — project scaffolding, CI/CD templates, deployment automation, and Open-Source local PKI.

> Part of the [ContextUnity](https://contextunity.dev) service mesh.

## Capabilities

cu.workshop acts as the developer control plane (DX) for managing ContextUnity integrations. It replaces the old "Runtime Pushing" pattern with a **Dynamic Push Architecture** orientation.

- **Project Scaffolding (`new`)** — Auto-generates `contextunity.project.yaml`, base prompts, and Docker Compose configurations for new integrations.
- **Local PKI / Token Authority (`mint`)** — Acts as the Open-Source analog to `cu.shield`, generating HMAC-signed tokens for local development and testing. (Note: The core functionality is maintained in `cu.core.cli.mint`).
- **Visual Builder Integration** — Handles exporting visually configured routing graphs and tools back to version-controlled `.yaml` manifests.
- **CI/CD Deployment** — Generates Ansible playbooks and deployment templates for remote execution of client projects.

## Structure

```
cu.workshop/
├── cicd/           # CI/CD pipeline templates
├── src/cu.workshop/  # CLI logic, template scaffolding, generator
└── pyproject.toml
```

## Ecosystem

| Service | Role |
|---|---|
| [cu.core](https://cu.core.dev) | Shared kernel — types, protocols, contracts |
| [cu.brain](https://cu.brain.dev) | Semantic memory — knowledge & vector storage |
| [cu.router](https://cu.router.dev) | Agent orchestration — LangGraph + plugins |
| [cu.worker](https://cu.worker.dev) | Durable workflows — Temporal infrastructure |
| **cu.workshop** | CI/CD toolkit ← *you are here* |

## License

Apache License 2.0
