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
- **crypto**: ephemeral tokens in RAM-backed SQLite, optional Fernet encryption
- **config**: pydantic-settings with CONTEXTZERO_ env prefix
- **audio**: optional dsp pipeline (future — not implemented)

## current status

- ✅ Anonymizer (mask/unmask pipeline) — DONE
- ✅ PersonaEngine (template management, session binding, prompt injection) — DONE
- ✅ PrivacyMiddleware (Router integration contract) — DONE
- ✅ ZeroConfig (pydantic-settings) — DONE
- ✅ Masking layer (PIIMasker, PIIUnmasker, MappingStore) — DONE (shared with Shield)
- ✅ 70 tests passing, build passing
- ⬜ Wired into Router graph (CONTEXTZERO_ENABLED=true)
- ⬜ ContextUnit.security scopes for anonymize/deanonymize
- ⬜ Voice morphing (future)

## integration milestones

1. ~~add ContextZero client/middleware contract in Router outbound LLM path~~ — DONE (PrivacyMiddleware)
2. define `ContextUnit.security` scopes for anonymize/deanonymize operations
3. integrate with ContextShield policy outcomes (mask before external calls)
4. add audit/provenance fields for privacy transformations
5. wire PrivacyMiddleware into Router graph nodes (CONTEXTZERO_ENABLED=true)
6. add optional voice path for realtime services

## done criteria

- Router can run with `CONTEXTZERO_ENABLED=true` and route outbound prompts through ContextZero
- trace/provenance captures anonymization/deanonymization boundaries
- regression tests verify no raw PII is sent to external providers when enabled
