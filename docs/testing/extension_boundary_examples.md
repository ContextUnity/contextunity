---
title: "Extension Boundary Examples"
doc_type: contract
---

# Extension Boundary Examples

Extensions (`extensions/`) are vertical business integrations. They must never dictate platform behavior.

## Allowed
- Implementing a Commerce-owned graph/toolkit inside `extensions/commerce/`
  using public Core/Router contracts.
- An extension importing typed SDK contracts from `packages/core`.

## Forbidden
- Modifying `packages/core/protos/` to add an e-commerce specific field.
- Modifying `services/router/` to hardcode `commerce` logic.
- A platform service importing `contextunity.commerce` to make its normal
  startup or tests succeed.
