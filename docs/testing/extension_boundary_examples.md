---
title: "Extension Boundary Examples"
doc_type: guide
---

# Extension Boundary Examples

Extensions (sibling repositories such as `contextunity-ext-commerce` and `contextunity-ext-kb`) are vertical business integrations. They must never dictate platform behavior.

## Allowed
- Implementing a Commerce-owned graph/toolkit inside `contextunity-ext-commerce`
  using public Core/Router contracts.
- An extension importing typed SDK contracts from `packages/core`.

## Forbidden
- Modifying `packages/core/protos/` to add an e-commerce specific field.
- Modifying `services/router/` to hardcode `commerce` logic.
- A platform service importing `contextunity.commerce` to make its normal
  startup or tests succeed.
