# pydantic-ai pattern adoption plan

## goal

Standardize LLM output handling with typed schemas, retries, and validation across services.

## target services

- `cu.core`: shared typed contracts
- `cu.router`: structured generation and tool schema handling
- `cu.commerce`: typed enrichment outputs
- optional follow-up in `cu.worker` and `cu.brain`

## implementation phases

1. Introduce shared structured output utilities in `cu.core`.
2. Add typed generation wrappers in `cu.router`.
3. Replace ad-hoc parsing paths in service logic.
4. Add retries for schema validation failures.
5. Add evaluation fixtures and contract tests.

## done criteria

- No critical flow depends on manual JSON parsing.
- Structured output paths are covered by tests.
- Service docs reference typed output contracts.
