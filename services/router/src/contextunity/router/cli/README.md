# Router CLI (`contextrouter`)

## CLI ownership

`contextrouter` remains the Router service CLI. The root `contextunity router`
group owns manifest validation and model-pool inspection. See the
[CLI architecture](../../../../../../docs/architecture/cli-architecture.md).

## Current Commands

| Command | What it does | Notes |
|---------|-------------|-------|
| `contextrouter serve` | Starts the Router gRPC server | Service entrypoint. |
| `contextrouter models generate` | Smoke-tests a single LLM adapter | Dev utility. Calls `model_registry.create_llm()` directly, bypasses Router pipeline. Uses bootstrap `get_auth_metadata()` to satisfy SecureNode token checks. |
| `contextrouter models test-multimodal` | Tests text/image/audio/video/stream across providers | Same as above but iterates all configured providers. |

## Entry Point

Registered in `pyproject.toml` as:

```toml
[project.scripts]
contextrouter = "contextunity.router.cli.app:main"
```
