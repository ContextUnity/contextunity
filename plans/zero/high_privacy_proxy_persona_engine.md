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

- **runtime**: edge proxy (go / workers) or python middleware
- **pii detection**: regex + presidio/wasm detectors
- **crypto**: ephemeral aes-256 keys in ram only
- **audio**: optional dsp pipeline (`ffmpeg`/`sox`)

## current status

- architecture concept exists
- implementation in ContextUnity codebase is not wired into Router graph yet
- downstream project graphs do not yet have a standardized ContextZero integration contract

## integration milestones

1. add ContextZero client/middleware contract in Router outbound LLM path
2. define `ContextUnit.security` scopes for anonymize/deanonymize operations
3. integrate with ContextShield policy outcomes (mask before external calls)
4. add audit/provenance fields for privacy transformations
5. add optional voice path for realtime services

## done criteria

- Router can run with `CONTEXTZERO_ENABLED=true` and route outbound prompts through ContextZero
- trace/provenance captures anonymization/deanonymization boundaries
- regression tests verify no raw PII is sent to external providers when enabled
