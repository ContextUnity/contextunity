# ContextZero — Full Documentation

**Privacy Proxy and PII Anonymization for ContextUnity**

ContextZero provides a privacy boundary before external LLM calls. It anonymizes PII, injects personas, and restores protected values in outputs.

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
│  ├── proxy.py             ← ProxyService (anonymize/deanonymize/session) │
│  ├── config.py            ← ZeroConfig (pydantic-settings, CONTEXTZERO_) │
│  ├── personas.py          ← PersonaEngine + templates                    │
│  ├── middleware.py        ← PrivacyMiddleware (Router integration)       │
│  ├── anonymizer.py        ← Anonymizer (legacy, uses masking layer)      │
│  ├── graph.py             ← LangGraph privacy pipeline (8 nodes)         │
│  │                                                                       │
│  ├── masking/             ← PII masking subsystem                        │
│  │   ├── config.py        ← MaskingConfig, EntityRule, ColumnRule        │
│  │   ├── masker.py        ← PIIMasker (text + tabular)                   │
│  │   ├── unmasker.py      ← PIIUnmasker (restore values)                │
│  │   ├── store.py         ← MappingStore (session-scoped token vault)    │
│  │   ├── scanner.py       ← PostMaskScanner (leak detection)             │
│  │   ├── encryption.py    ← PlaintextBackend, EphemeralAES256Backend     │
│  │   └── tokens.py        ← Token generation (deterministic, secure)     │
│  │                                                                       │
│  ├── qa/                  ← QA / BulkRunner for testing                  │
│  │   └── runner.py        ← BulkRunner batch testing                     │
│  │                                                                       │
│  └── service/             ← gRPC server                                  │
│      └── __init__.py      ← ZeroServicer + serve() entrypoint            │
│                                                                          │
│  protos/ (in contextcore)                                                │
│  └── zero.proto           ← 6 RPCs: Anonymize, Deanonymize, ScanPII,    │
│                              ProcessPrompt, DestroySession, GetStats     │
└──────────────────────────────────────────────────────────────────────────┘
```

---

## Core Components

### ProxyService

The central orchestrator for privacy operations:

```python
from contextzero import ProxyService, ProxyRequest, DeanonymizeRequest
from contextzero.masking import MaskingConfig

proxy = ProxyService.create(masking_config=MaskingConfig())

# Anonymize
resp = proxy.anonymize(ProxyRequest(
    prompt="Пацієнт Іваненко, тел. +380501234567",
    session_id="session-1",
))
print(resp.anonymized_prompt)  # "Пацієнт NM_7f3a, тел. PH_2b1c"
print(resp.entities_masked)    # 2

# Deanonymize
restored = proxy.deanonymize(DeanonymizeRequest(
    text=resp.anonymized_prompt,
    session_id="session-1",
))

# Destroy session (wipes AES keys from RAM)
proxy.destroy_session("session-1")
```

### Masking Layer

Configurable per consumer (e.g., NSZU project uses medical entity rules):

```python
from contextzero.masking import MaskingConfig, EntityRule

config = MaskingConfig(
    text_entity_rules=[
        EntityRule(entity_type="doctor", prefix="DOC"),
        EntityRule(entity_type="patient", prefix="PAT"),
        EntityRule(entity_type="episode", prefix="EPI"),
    ],
)
```

### LangGraph Pipeline

8-node privacy graph for automated anonymize→forward→deanonymize:

```
session_init → anonymize → leak_check → persona_inject →
forward_to_llm → deanonymize → audit → session_cleanup → END
```

```python
from contextzero.graph import compile_zero_graph

graph = compile_zero_graph()
result = graph.invoke({
    "original_prompt": "Доктор Петренко...",
    "forward_to_llm": False,  # Dry-run mode
})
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
