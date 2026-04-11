# shield and zero integration gap

## objective

Close the runtime integration gap for `contextunity.shield` and `cu.zero` in:

- Router dispatcher graph (`services/router/.../dispatcher_agent`)
- external project agent graphs

## current state

- Router dispatcher graph has no direct Shield/Zero middleware or tool integration.
- downstream project agent graphs may implement optional Shield hooks.
- downstream project agent graphs currently have no standardized cu.zero contract.

## required changes

1. **Router pre-llm guard layer**
   - add optional Shield hook before outbound model/tool calls
   - emit trace markers for allow/block/deescalate decisions
2. **Router privacy boundary**
   - add optional cu.zero anonymize/deanonymize contract for outbound LLM traffic
3. **project graph alignment**
   - keep Shield optional path, add explicit config visibility in project docs/settings
   - add optional cu.zero hook similar to Shield toggle
4. **tests and docs**
   - integration tests for enabled/disabled behavior
   - update service docs and plan indexes after implementation

## done criteria

- `CU_SHIELD_ENABLED` and `CU_ZERO_ENABLED` can be toggled in Router runtime config.
- downstream projects can run with Shield-only, Zero-only, both, or neither (deterministic behavior).
- traces and audit logs clearly show whether masking/anonymization was applied.
