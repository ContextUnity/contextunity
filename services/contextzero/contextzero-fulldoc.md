# ContextZero — Full Documentation

**Privacy Proxy for ContextUnity** — PII detection, data anonymization, persona engine, and privacy-preserving AI pipelines.

---

## Overview

ContextZero sits between your application and any LLM provider, ensuring personal data never leaves the trust boundary. It provides:

- **PII Anonymization** — Regex-based entity detection with configurable rules
- **Ephemeral Encryption** — AES-256 session keys in RAM only (never persisted)
- **Persona Engine** — Template-based system prompt injection
- **Privacy Middleware** — Drop-in integration for Router outbound path
- **LangGraph Pipeline** — Full anonymize→check→forward→deanonymize graph
- **gRPC Service** — Standalone service with ContextUnit envelope

### Design Philosophy

1. **Ephemeral by Default** — Keys exist only in RAM, destroyed with the session
2. **Zero Trust** — No PII touches external services
3. **Consumer-Configurable** — Each project defines its own PII rules
4. **Pluggable Encryption** — Plaintext for dev, AES-256 for production

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────────────┐
│                             ContextZero                                  │
├──────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│  src/contextzero/                                                        │
│  ├── __init__.py          ← Public API exports                           │
│  ├── __main__.py          ← CLI server entrypoint                        │
│  ├── proxy.py             ← ProxyService (session mgmt, rule merging)    │
│  ├── config.py            ← ZeroConfig (pydantic-settings, CONTEXTZERO_) │
│  ├── persona.py           ← PersonaEngine + templates                    │
│  ├── middleware.py        ← PrivacyMiddleware (Router integration)       │
│  ├── anonymizer.py        ← Anonymizer (uses masking layer)              │
│  ├── graph.py             ← LangGraph privacy pipeline (8 nodes)         │
│  │                                                                       │
│  ├── masking/             ← PII masking subsystem                        │
│  │   ├── config.py        ← MaskingConfig, EntityRule                    │
│  │   ├── defaults.py      ← DEFAULT_MASKING_CONFIG + named rule consts   │
│  │   ├── masker.py        ← PIIMasker (text + tabular)                   │
│  │   ├── unmasker.py      ← PIIUnmasker (restore values)                │
│  │   ├── store.py         ← MappingStore (session-scoped token vault)    │
│  │   ├── scanner.py       ← PostMaskScanner (leak detection)             │
│  │   ├── encryption.py    ← PlaintextBackend, EphemeralAES256Backend     │
│  │   └── tokens.py        ← Token generation (deterministic, secure)     │
│  │                                                                       │
│  ├── qa.py               ← QA / BulkRunner batch testing                │
│  │                                                                       │
│  └── service/             ← gRPC server                                  │
│      ├── __init__.py      ← ZeroServicer + serve() entrypoint            │
│      └── interceptors.py  ← gRPC interceptors                            │
│                                                                          │
│  protos/ (in contextcore)                                                │
│  └── zero.proto           ← 6 RPCs: Anonymize, Deanonymize, ScanPII,    │
│                              ProcessPrompt, DestroySession, GetStats     │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## Core Components

### Default Entity Rules (`masking/defaults.py`)

Zero ships with `DEFAULT_MASKING_CONFIG` — a set of named rule constants:

| Constant | Prefix | Detects |
|----------|--------|---------|
| `UKRAINIAN_NAME` | `PER` | Прізвище Ім'я По-батькові (Cyrillic) |
| `LATIN_NAME` | `PER` | First Last (Latin) |
| `UKRAINIAN_PHONE` | `PHN` | +380XXXXXXXXX |
| `INTERNATIONAL_PHONE` | `PHN` | +NNNNNNNNNNN (10-13 digits) |
| `EMAIL` | `EML` | user@domain.tld |
| `RNOKPP` | `RNO` | 10-digit national ID |

Rules are individually importable for cherry-picking:

```python
from contextzero.masking.defaults import UKRAINIAN_NAME, EMAIL, DEFAULT_MASKING_CONFIG
from contextzero.masking import MaskingConfig, EntityRule

# Use all defaults
proxy = ProxyService.create(masking_config=DEFAULT_MASKING_CONFIG)

# Or compose a custom config
custom = MaskingConfig(text_entity_rules=[UKRAINIAN_NAME, EMAIL])
```

### ProxyService

The central orchestrator for privacy operations. Supports per-call rule merging:

```python
from contextzero.proxy import ProxyService, ProxyRequest, DeanonymizeRequest
from contextzero.masking import DEFAULT_MASKING_CONFIG, EntityRule

proxy = ProxyService.create(masking_config=DEFAULT_MASKING_CONFIG)

# Anonymize (with optional project-specific rules)
resp = proxy.anonymize(ProxyRequest(
    prompt="Пацієнт Іваненко Олег, паспорт АА 123456, тел. +380501234567",
    session_id="session-1",
    entity_rules=[  # ← merged with server defaults for this session
        EntityRule(entity_type="passport", prefix="PSP", pattern=r"[А-ЯІЇЄҐ]{2}\s?\d{6}"),
    ],
))
print(resp.anonymized_prompt)  # "Пацієнт PER_7f3a, паспорт PSP_12ef, тел. PHN_2b1c"
print(resp.entities_masked)    # 3

# Deanonymize
restored = proxy.deanonymize(DeanonymizeRequest(
    text=resp.anonymized_prompt,
    session_id="session-1",
))

# Destroy session (wipes AES keys from RAM)
proxy.destroy_session("session-1")
```

### Project-Specific Entity Rules via gRPC

Projects pass additional rules in the Anonymize `entity_rules` payload field.
Rules are merged with `DEFAULT_MASKING_CONFIG` when creating a new session:

```python
from contextcore import ContextUnit, context_unit_pb2, zero_pb2_grpc
from contextcore.grpc_utils import create_channel_sync

channel = create_channel_sync("localhost:50053")
stub = zero_pb2_grpc.ZeroServiceStub(channel)

unit = ContextUnit(
    payload={
        "prompt": "Паспорт АА 123456, ЄДРПОУ 12345678",
        "session_id": "my-session",
        "entity_rules": [
            {"entity_type": "passport", "prefix": "PSP", "pattern": r"[А-ЯІЇЄҐ]{2}\s?\d{6}"},
            {"entity_type": "edrpou",   "prefix": "EDR", "pattern": r"\b\d{8}\b"},
        ],
    },
)
resp = stub.Anonymize(unit.to_protobuf(context_unit_pb2))
# anonymized → "Паспорт PSP_12ef, ЄДРПОУ EDR_9522"
```

Each rule dict requires: `entity_type` (str), `prefix` (2-5 uppercase chars), `pattern` (regex).
Invalid rules are skipped with a warning.

### Session Lifecycle

```
Anonymize(prompt, session_id, entity_rules?) → anonymized_prompt, session_id
    ↓  LLM sees only PER_xxxx / PHN_xxxx tokens
Deanonymize(text, session_id) → restored_text
    ↓
DestroySession(session_id) → AES keys wiped from RAM, data unrecoverable
```

### LangGraph Pipeline

8-node privacy graph for automated anonymize→forward→deanonymize:

```
session_init → anonymize → leak_check → persona_inject →
forward_to_llm → deanonymize → audit → session_cleanup → END
```

### gRPC Service

Standalone server with ContextUnit envelope:

```bash
python -m contextzero --port 50053
```

Proto RPCs: `Anonymize`, `Deanonymize`, `ScanPII`, `ProcessPrompt`, `DestroySession`, `GetStats`

---

## Router Integration

### As LangChain Tools (Dispatcher Agent)

Tools are auto-registered when `contextzero` is installed:

- `anonymize_text` — Mask PII before LLM calls
- `deanonymize_text` — Restore PII in responses
- `check_pii` — Audit scan without modification
- `apply_persona` — Inject persona instructions
- `destroy_privacy_session` — Wipe encryption keys

Dual-mode: local package OR gRPC (set `CONTEXTZERO_GRPC_HOST`).

### As LangGraph Subgraph

Registered as `privacy_proxy` builtin graph in Router dispatcher:

```python
# In Router's dispatcher.py
from contextzero.graph import build_zero_graph
graph_registry.register("privacy_proxy", build_zero_graph, builtin=True)
```

---

## Security Model

- **Ephemeral AES-256** encryption — keys live only in RAM
- **Session-scoped** — each session has isolated key material
- **PostMaskScanner** — verifies no PII leaks post-anonymization
- **destroy_session()** — irreversibly wipes encryption keys

---

## Configuration

All settings via environment variables with `CONTEXTZERO_` prefix:

| Variable | Default | Description |
|---|---|---|
| `CONTEXTZERO_ENCRYPTION_BACKEND` | `ephemeral_aes256` | Encryption mode |
| `CONTEXTZERO_LOG_LEVEL` | `INFO` | Log level |
| `CONTEXTZERO_GRPC_HOST` | — | gRPC service address (for remote mode) |

---

## Testing

```bash
# All tests
uv run pytest services/contextzero/tests/ -v

# Service tests only
uv run pytest services/contextzero/tests/test_service.py -v

# Graph tests only
uv run pytest services/contextzero/tests/test_graph.py -v
```

**108 tests passing** as of v0.1.0.

---

## Dependencies

Core (lightweight):
- `pydantic`, `pydantic-settings`

Optional:
- `cryptography` — AES-256 encryption
- `langgraph` — Privacy pipeline graph
- `grpcio`, `contextcore` — gRPC service

---

*Last updated: February 2026*
