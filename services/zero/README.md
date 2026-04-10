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
from contextunity.zero import PrivacyMiddleware, ZeroConfig
from contextunity.zero.masking import MaskingConfig, EntityRule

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
from contextunity.zero import Anonymizer
from contextunity.zero.masking import MappingStore, MaskingConfig, EntityRule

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
from contextunity.zero import PersonaEngine, PersonaTemplate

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
src/contextunity/zero/
├── __init__.py       # Public API exports
├── config.py         # ZeroConfig (pydantic-settings, CU_ZERO_ prefix)
├── anonymizer.py     # Anonymizer — mask/unmask pipeline
├── persona.py        # PersonaEngine, PersonaTemplate, Persona
├── middleware.py      # PrivacyMiddleware — Router integration contract
├── proxy.py          # ProxyService — session management with per-call rule merging
├── service/          # gRPC service (ZeroServicer)
│   └── __init__.py   # Anonymize, Deanonymize, ScanPII, DestroySession RPCs
└── masking/          # Low-level PII masking (shared with ContextShield)
    ├── config.py     # MaskingConfig, EntityRule
    ├── defaults.py   # DEFAULT_MASKING_CONFIG — built-in Ukrainian + int'l PII rules
    ├── masker.py     # PIIMasker — text & DataFrame masking
    ├── unmasker.py   # PIIUnmasker — token → real value restoration
    ├── store.py      # MappingStore — encrypted token↔value storage (SQLite)
    ├── scanner.py    # PostMaskScanner — leak detection
    ├── encryption.py # FernetBackend / PlaintextBackend
    └── tokens.py     # TokenGenerator
```

## gRPC Service

ContextZero runs as a gRPC service (port `50053`). Projects call it via `zero.proto`:

### Anonymize (with project-specific rules)

```python
from contextunity.core import ContextUnit, context_unit_pb2, zero_pb2_grpc
from contextunity.core.grpc_utils import create_channel_sync

channel = create_channel_sync("localhost:50053")
stub = zero_pb2_grpc.ZeroServiceStub(channel)

unit = ContextUnit(
    payload={
        "prompt": "Пацієнт Іванов Іван, тел. +380501234567",
        "session_id": "my-session-123",
        # Project-specific rules — merged with server defaults
        "entity_rules": [
            {"entity_type": "passport", "prefix": "PSP", "pattern": r"[А-ЯІЇЄҐA-Z]{2}\s?\d{6}"},
            {"entity_type": "edrpou",   "prefix": "EDR", "pattern": r"\b\d{8}\b"},
        ],
    },
)
resp = stub.Anonymize(unit.to_protobuf(context_unit_pb2))
result = ContextUnit.from_protobuf(resp)
# result.payload["anonymized_prompt"] → "Пацієнт PER_d283, тел. PHN_f362"
# result.payload["session_id"] → "my-session-123"
# result.payload["entities_masked"] → 2
```

### Deanonymize & DestroySession

```python
# Restore PII in LLM response
unit = ContextUnit(payload={"text": "PER_d283 виписаний", "session_id": "my-session-123"})
resp = stub.Deanonymize(unit.to_protobuf(context_unit_pb2))
# result.payload["restored_text"] → "Іванов Іван виписаний"

# Wipe session keys from RAM
unit = ContextUnit(payload={"session_id": "my-session-123"})
stub.DestroySession(unit.to_protobuf(context_unit_pb2))
```

### Default Entity Rules

These rules are always active on the server. Projects can add more via `entity_rules`.

| Type | Prefix | Pattern | Example |
|------|--------|---------|---------|
| Ukrainian names | `PER` | `[А-ЯІЇЄҐ]...\s+...` | Іванов Іван Петрович |
| Latin names | `PER` | `[A-Z]...\s+[A-Z]...` | John Smith |
| UA phone | `PHN` | `\+?380\d{9}` | +380501234567 |
| Int'l phone | `PHN` | `\+\d{10,13}` | +12025551234 |
| Email | `EML` | `[a-zA-Z0-9._%+-]+@...` | user@example.com |
| РНОКПП | `RNO` | `\b\d{10}\b` | 1234567890 |

### Adding Project-Specific Rules

Pass `entity_rules` in the Anonymize payload. Each rule is a dict with:
- `entity_type` (str) — semantic label (e.g. `"passport"`, `"medical_code"`)
- `prefix` (str) — 2-5 uppercase chars for the token (e.g. `"PSP"`)
- `pattern` (str) — regex pattern to match

Rules are merged with server defaults and only apply to the session being created.

## Configuration

All config via `CU_ZERO_` environment prefix:

| Variable | Default | Description |
|----------|---------|-------------|
| `CU_ZERO_ENABLED` | `false` | Enable privacy proxy globally |
| `CU_ZERO_ANONYMIZE_OUTBOUND` | `true` | Mask PII before LLM calls |
| `CU_ZERO_RESTORE_INBOUND` | `true` | Unmask PII in LLM responses |
| `CU_ZERO_PERSONA_ENABLED` | `false` | Enable persona injection |
| `CU_ZERO_DEFAULT_PERSONA` | `neutral` | Default persona template |
| `CU_ZERO_SESSION_KEY_TTL_SECONDS` | `3600` | Ephemeral AES-256 session key TTL |
| `CU_ZERO_AUDIT_ENABLED` | `true` | Log anonymization events |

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
from contextunity.zero import PrivacyMiddleware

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
uv run pytest services/zero/tests/ -v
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
