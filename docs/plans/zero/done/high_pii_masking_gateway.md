# pii masking gateway plan

## objective

Provide a reusable PII masking/unmasking layer for LLM-bound payloads.

## capabilities

- deterministic tokenization of detected entities
- reversible mappings with encrypted storage
- configurable entity rules
- request-scoped masking contexts

## integration points

- pre-LLM masking hook
- post-LLM unmasking hook
- trace metadata with non-sensitive diagnostics

## done criteria

- masking can be enabled per request path
- unmasking is deterministic and audited
- no raw sensitive fields are emitted to external model providers when enabled
