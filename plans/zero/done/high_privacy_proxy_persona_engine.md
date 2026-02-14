# contextzero privacy proxy and persona engine

## source

Consolidated into ContextUnity service planning structure as a project-agnostic plan.

## summary

ContextZero provides a privacy boundary before external LLM calls:

- anonymize input (PII redaction + hashing)
- inject persona layer
- restore protected values in output
- optionally apply voice morphing for audio flows

Pipeline:
`request -> contextzero -> contextrouter -> llm -> contextzero -> output`

## technical baseline

- **runtime**: Python middleware (PrivacyMiddleware)
- **pii detection**: regex-based entity rules (configurable per consumer)
- **crypto**: ephemeral AES-256 in RAM, optional Fernet encryption
- **config**: pydantic-settings with CONTEXTZERO_ env prefix
- **grpc**: ZeroService proto (6 RPCs) with ContextUnit envelope
- **graph**: LangGraph 8-node pipeline (anonymize→check→forward→deanonymize)
- **audio**: optional dsp pipeline (future — not implemented)

## current status

- ✅ Anonymizer (mask/unmask pipeline) — DONE
- ✅ PersonaEngine (template management, session binding, prompt injection) — DONE
- ✅ PrivacyMiddleware (Router integration contract) — DONE
- ✅ ZeroConfig (pydantic-settings) — DONE
- ✅ Masking layer (PIIMasker, PIIUnmasker, MappingStore) — DONE (shared with Shield)
- ✅ LangGraph privacy pipeline (8-node graph) — DONE
- ✅ gRPC service (ZeroServicer + serve entrypoint) — DONE
- ✅ Router tools (anonymize/deanonymize/check_pii/persona/destroy) — DONE
- ✅ Dual-mode tools (local + RPC auto-discovery) — DONE
- ✅ Registered as Router builtin graph (privacy_proxy) — DONE
- ✅ 108 tests passing, build passing — DONE
- ✅ fulldoc documentation — DONE
- ⬜ ContextUnit.security scopes for anonymize/deanonymize
- ⬜ Voice morphing (future)

## integration milestones

1. ~~add ContextZero client/middleware contract in Router outbound LLM path~~ — DONE (PrivacyMiddleware)
2. ~~define gRPC service proto (ZeroService, 6 RPCs)~~ — DONE (zero.proto)
3. ~~implement gRPC server (ZeroServicer)~~ — DONE (service/__init__.py)
4. ~~create LangGraph privacy pipeline~~ — DONE (graph.py)
5. ~~register as Router dispatcher tools with dual-mode~~ — DONE
6. ~~register as Router builtin graph (privacy_proxy)~~ — DONE
7. define `ContextUnit.security` scopes for anonymize/deanonymize operations
8. integrate with ContextShield policy outcomes (mask before external calls)
9. add audit/provenance fields for privacy transformations
10. wire PrivacyMiddleware into Router graph nodes (CONTEXTZERO_ENABLED=true)
11. add optional voice path for realtime services

## done criteria

- Router can run with `CONTEXTZERO_ENABLED=true` and route outbound prompts through ContextZero
- trace/provenance captures anonymization/deanonymization boundaries
- regression tests verify no raw PII is sent to external providers when enabled
