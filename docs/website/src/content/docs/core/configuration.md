---
title: Configuration
description: SharedConfig reference and environment variables for ContextCore.
---

ContextCore uses Pydantic `BaseSettings` for all configuration. Values come from environment variables or `.env` files.

## SharedConfig

```python
from contextcore.config import SharedConfig

config = SharedConfig()
```

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `LOG_LEVEL` | `INFO` | Logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`) |
| `LOG_FORMAT` | `json` | Log format (`json` or `text`) |
| `BRAIN_HOST` | `localhost:50051` | ContextBrain gRPC address |
| `ROUTER_HOST` | `localhost:50052` | ContextRouter gRPC address |
| `WORKER_HOST` | `localhost:50053` | ContextWorker gRPC address |
| `SHIELD_HOST` | `localhost:50054` | ContextShield gRPC address |
| `OPENAI_API_KEY` | — | OpenAI API key |
| `ANTHROPIC_API_KEY` | — | Anthropic API key |
| `GOOGLE_PROJECT_ID` | — | Google Cloud project ID |
| `SIGNING_BACKEND` | `unsigned` | Token signing backend (`ed25519`, `unsigned`, `kms`) |
| `ED25519_PRIVATE_KEY` | — | Ed25519 private key (base64) |

### Adding New Config Options

1. Add field to `SharedConfig` in `config.py`:
```python
class SharedConfig(BaseSettings):
    my_new_option: str = Field(default="", env="MY_NEW_OPTION")
```

2. Document in README
3. Add tests

:::note
Never use `os.environ.get()` directly. Always use `SharedConfig` — it provides validation, type safety, and documentation.
:::
