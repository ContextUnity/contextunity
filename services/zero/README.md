# ContextZero

[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Commercial-red.svg)](LICENSE.md)

ContextZero is the **Privacy Proxy** for the [ContextUnity](https://github.com/ContextUnity) ecosystem — PII anonymization, persona engine, and ephemeral encryption for privacy-preserving AI pipelines.

> **Enterprise Service** — requires a commercial license.

---

## What it does

- **PII Anonymization** — regex-based entity detection with YAML-configurable rules
- **Ephemeral Encryption** — AES-256 session keys in RAM only (never persisted)
- **Persona Engine** — template-based system prompt injection
- **LangGraph Pipeline** — 8-node anonymize → forward → deanonymize graph
- **gRPC Service** — standalone service with ContextUnit envelope

---

## Quick Start

```bash
# Start gRPC service (port 50053)
uv run contextzero serve

# Run tests
uv run --package contextunity-zero pytest
```

### Anonymizer

```python
from contextunity.zero import Anonymizer
from contextunity.zero.masking import MappingStore, MaskingConfig, EntityRule

store = MappingStore(session_id="my-session")
config = MaskingConfig(
    text_entity_rules=[
        EntityRule(entity_type="doctor", prefix="DOC", pattern=r"Іваненко|Петренко"),
    ]
)
anon = Anonymizer(store=store, config=config)

result = anon.anonymize("Доктор Іваненко призначив лікування")
# result.text → "Доктор DOC_7f3a призначив лікування"

restored = anon.deanonymize(llm_response)
```

### Privacy Middleware (Router Integration)

```python
from contextunity.zero import PrivacyMiddleware, ZeroConfig

middleware = PrivacyMiddleware.from_config()
response, ctx = await middleware.process(
    prompt="Call +380501234567",
    llm_call=my_llm_function,
)
```

---

## Configuration

All config via `CU_ZERO_` environment prefix:

| Variable | Default | Description |
|----------|---------|-------------|
| `CU_ZERO_ENABLED` | `false` | Enable privacy proxy globally |
| `CU_ZERO_PERSONA_ENABLED` | `false` | Enable persona injection |
| `CU_ZERO_SESSION_KEY_TTL_SECONDS` | `3600` | Ephemeral AES-256 key TTL |

---

## Further Reading

- **Full Documentation**: [ContextZero on Astro Site](../../docs/website/src/content/docs/zero.mdx)
- **Agent Boundaries & Golden Paths**: [AGENTS.md](AGENTS.md)

## License

This project is licensed under a commercial license. See [LICENSE.md](LICENSE.md).
