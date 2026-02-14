# ContextZero

**Privacy proxy, PII anonymization, and persona engine** for the ContextUnity ecosystem.

## Overview

ContextZero provides a privacy boundary before external LLM calls:
- **Anonymize** input (PII redaction + hashing with ephemeral tokens)
- **Inject persona** layer (synthetic identity, system prompts)
- **Restore** protected values in LLM output
- Works seamlessly with ContextRouter via `PrivacyMiddleware`

## Architecture

```
User Request → ContextZero (PrivacyMiddleware)
                    ↓
            [1. PII Detection & Masking]
            [2. Persona Injection]
                    ↓
            [Anonymized + Persona-enriched Request]
                    ↓
        ContextRouter → External LLM
                    ↓
        [LLM Response with Tokens]
                    ↓
        ContextZero → [3. PII Restoration] → Clean Response
```

## Quick Start

### Full Pipeline (recommended)

```python
from contextzero import PrivacyMiddleware, ZeroConfig
from contextzero.masking import MaskingConfig, EntityRule

# Define what PII to detect
masking_config = MaskingConfig(
    text_entity_rules=[
        EntityRule(entity_type="phone", prefix="PHN", pattern=r"\+380\d{9}"),
        EntityRule(entity_type="email", prefix="EML", pattern=r"[\w.]+@[\w.]+\.\w+"),
    ]
)

# Create middleware
config = ZeroConfig(enabled=True, persona_enabled=True)
middleware = PrivacyMiddleware.from_config(masking_config=masking_config, config=config)

# Wrap any async LLM call
response, ctx = await middleware.process(
    prompt="Зателефонуйте +380501234567",
    llm_call=my_llm_function,
    persona_name="professional",
)
# response has PII restored
# ctx has full audit trail
```

### Low-Level Anonymizer

```python
from contextzero import Anonymizer
from contextzero.masking import MappingStore, MaskingConfig, EntityRule

store = MappingStore(session_id="my-session")
config = MaskingConfig(
    text_entity_rules=[
        EntityRule(entity_type="doctor", prefix="DOC", pattern=r"Іваненко|Петренко"),
    ]
)
anon = Anonymizer(store=store, config=config)

# Before LLM call
result = anon.anonymize("Доктор Іваненко призначив лікування")
# result.text → "Доктор DOC_7f3a призначив лікування"
# result.entities_masked → 1

send_to_llm(result.text)

# After LLM response
restored = anon.deanonymize(llm_response)
# "Іваненко" is restored
```

### Persona Engine

```python
from contextzero import PersonaEngine, PersonaTemplate

engine = PersonaEngine()

# Use builtin template
persona = engine.create_persona("professional", session_id="sess-1")
enriched = persona.inject_into_prompt("What is the best approach?")
# enriched starts with professional system prompt

# Register custom template
engine.register_template(PersonaTemplate(
    name="ecommerce",
    display_name="E-Commerce Assistant",
    system_prompt="You are a product specialist...",
    traits={"tone": "friendly", "domain": "retail"},
    language="uk",
))
```

## Modules

```
src/contextzero/
├── __init__.py       # Public API exports
├── config.py         # ZeroConfig (pydantic-settings, CONTEXTZERO_ prefix)
├── anonymizer.py     # Anonymizer — mask/unmask pipeline
├── persona.py        # PersonaEngine, PersonaTemplate, Persona
├── middleware.py      # PrivacyMiddleware — Router integration contract
└── masking/          # Low-level PII masking (shared with ContextShield)
    ├── config.py     # MaskingConfig, EntityRule
    ├── masker.py     # PIIMasker — text & DataFrame masking
    ├── unmasker.py   # PIIUnmasker — token → real value restoration
    ├── store.py      # MappingStore — encrypted token↔value storage (SQLite)
    ├── scanner.py    # PostMaskScanner — leak detection
    ├── encryption.py # FernetBackend / PlaintextBackend
    └── tokens.py     # TokenGenerator
```

## Configuration

All config via `CONTEXTZERO_` environment prefix:

| Variable | Default | Description |
|----------|---------|-------------|
| `CONTEXTZERO_ENABLED` | `false` | Enable privacy proxy globally |
| `CONTEXTZERO_ANONYMIZE_OUTBOUND` | `true` | Mask PII before LLM calls |
| `CONTEXTZERO_RESTORE_INBOUND` | `true` | Unmask PII in LLM responses |
| `CONTEXTZERO_PERSONA_ENABLED` | `false` | Enable persona injection |
| `CONTEXTZERO_DEFAULT_PERSONA` | `neutral` | Default persona template |
| `CONTEXTZERO_TOKEN_TTL_SECONDS` | `3600` | Ephemeral token TTL |
| `CONTEXTZERO_AUDIT_ENABLED` | `true` | Log anonymization events |

## Built-in Personas

| Name | Language | Description |
|------|----------|-------------|
| `neutral` | en | Helpful, accurate, concise assistant |
| `professional` | en | Formal advisor with evidence-based reasoning |
| `creative` | en | Creative writing assistant |
| `medical_ua` | uk | Медичний аналітик (no diagnoses) |

## Integration with ContextRouter

ContextZero is designed to sit in the ContextRouter outbound LLM path:

```python
# In ContextRouter graph node:
from contextzero import PrivacyMiddleware

middleware = PrivacyMiddleware.from_config()

async def llm_node(state):
    response, ctx = await middleware.process(
        prompt=state["user_query"],
        llm_call=router.generate,
    )
    state["response"] = response
    state["privacy_audit"] = ctx.metadata
    return state
```

## Security Model

- **Zero Persistence**: Ephemeral tokens in RAM-backed SQLite (`:memory:`)
- **Session Isolation**: Each session has its own token namespace
- **Encrypted Mappings**: Optional Fernet encryption for token↔value storage
- **Audit Trail**: All anonymization events logged (without PII)
- **Fail Secure**: If anonymization fails, the request is blocked

## Testing

```bash
uv run pytest services/contextzero/tests/ -v
```

## Dependencies

- `pydantic` — validation
- `pydantic-settings` — configuration
- `cryptography` (optional) — Fernet encryption for production

## ContextUnity Ecosystem

| Service | Role | Documentation |
|---|---|---|
| [ContextCore](https://contextcore.dev) | Shared kernel — types, protocols, contracts | [contextcore.dev](https://contextcore.dev) |
| [ContextBrain](https://contextbrain.dev) | Semantic memory — knowledge & vector storage | [contextbrain.dev](https://contextbrain.dev) |
| [ContextRouter](https://contextrouter.dev) | Agent orchestration — LangGraph + plugins | [contextrouter.dev](https://contextrouter.dev) |
| [ContextWorker](https://contextworker.dev) | Durable workflows — Temporal infrastructure | [contextworker.dev](https://contextworker.dev) |
| **ContextZero** | Privacy proxy — PII anonymization | *you are here* |

## License

This project is licensed under the terms specified in [LICENSE.md](LICENSE.md).
