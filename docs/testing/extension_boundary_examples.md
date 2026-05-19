# Extension Boundary Examples

Extensions (`extensions/`) are vertical business integrations. They must never dictate platform behavior.

## Allowed
- Implementing a custom `ProductEnricher` graph for `commerce`.
- Creating a new API route in `view` that imports from `extensions/commerce/`.

## Forbidden
- Modifying `packages/core/protos/` to add an e-commerce specific field.
- Modifying `services/router/` to hardcode `commerce` logic.
