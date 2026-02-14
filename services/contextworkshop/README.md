# ContextWorkshop

**CI/CD Toolkit for ContextUnity** — deployment pipelines, infrastructure templates, and release automation.

> Part of the [ContextUnity](https://contextunity.dev) service mesh.

## Status

🏗️ **Planning** — this package is a scaffold. The `cicd/` directory contains early pipeline templates.

## Planned Capabilities

- **GitHub Actions workflows** — CI/CD templates for all ContextUnity services
- **Docker Compose templates** — development and production compose files
- **Release automation** — version bumping, changelog generation, PyPI publishing
- **Infrastructure as Code** — Kubernetes manifests and Helm charts
- **Public upstream sync** — automated subtree push to public GitHub repos

## Structure

```
contextworkshop/
├── cicd/           # CI/CD pipeline templates (existing)
├── src/contextworkshop/  # Python utilities for release automation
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

## License

Apache License 2.0
