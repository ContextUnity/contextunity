# pydantic-ai pattern adoption plan

## goal

Standardize LLM output handling with typed schemas, retries, and validation across services.

## target services

- `contextunity.core`: shared typed contracts
- `contextunity.router`: structured generation and tool schema handling
- `contextunity.commerce`: typed enrichment outputs
- optional follow-up in `contextunity.worker` and `contextunity.brain`

## implementation phases

1. Introduce shared structured output utilities in `contextunity.core`.
2. Add typed generation wrappers in `contextunity.router`.
3. Replace ad-hoc parsing paths in service logic.
4. Add retries for schema validation failures.
5. Add evaluation fixtures and contract tests.

## done criteria

- No critical flow depends on manual JSON parsing.
- Structured output paths are covered by tests.
- Service docs reference typed output contracts.
