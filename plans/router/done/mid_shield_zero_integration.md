# shield and zero integration status

## purpose

Track service-level integration status for `ContextShield` and `ContextZero` in project-agnostic terms.

## current status

- Router graph has no direct runtime integration hook for Shield/Zero yet.
- Service plan for closure exists: `plans/router/shield_zero_integration_gap.md`.

## next actions

1. Add configurable pre/post LLM hooks for Shield and Zero.
2. Define common config flags and trace annotations.
3. Add integration tests for enabled/disabled behavior.
