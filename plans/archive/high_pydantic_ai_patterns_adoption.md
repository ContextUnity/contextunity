# pydantic-ai pattern adoption plan

## goal

Standardize LLM output handling with typed schemas, retries, and validation across services.

## target services

- `contextcore`: shared typed contracts
- `contextrouter`: structured generation and tool schema handling
- `contextcommerce`: typed enrichment outputs
- optional follow-up in `contextworker` and `contextbrain`

## implementation phases

1. Introduce shared structured output utilities in `contextcore`.
2. Add typed generation wrappers in `contextrouter`.
3. Replace ad-hoc parsing paths in service logic.
4. Add retries for schema validation failures.
5. Add evaluation fixtures and contract tests.

## done criteria

- No critical flow depends on manual JSON parsing.
- Structured output paths are covered by tests.
- Service docs reference typed output contracts.
