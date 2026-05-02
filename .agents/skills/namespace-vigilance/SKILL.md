---
name: namespace-vigilance
description: ContextUnity Namespace Vigilance — rules for PEP 420 namespaces and PyPI packages
---

# ContextUnity Namespace Vigilance

When working with packages, modules, or services in ContextUnity, you must adhere strictly to the following naming conventions to preserve the PEP 420 namespace structure and avoid corrupting downstream schemas or deployments.

## 1. Naming Conventions

*   **Internal Python Name**: All services and packages must use the `contextunity.*` namespace (e.g., `contextunity.core`, `contextunity.commerce.api`, `contextunity.view.dashboard`).
    *   **Prohibited**: `contextunity.commerce`, `contextunity.core`, `src.tasks`, `src.mcp`.
*   **PyPI Package Name**: All build artifacts published to PyPI must use the `contextunity-*` prefix (e.g., `contextunity-core`, `contextunity-commerce`).
    *   **Prohibited**: `contextunity.core`, `contextunity.core`.
*   **Django App Names**: Any AppConfig must define `name` strictly matching its python path: `name = 'contextunity.commerce.pim'`.

## 2. Django Migration / Schema Protection

**CRITICAL**: When migrating legacy apps (which were formerly standalone services) to the `contextunity.*` namespace, the *database tables must not be implicitly renamed*. 
If you rename `src.wiki` to `contextunity.commerce.wiki`, Django will attempt to look for a table named `wiki_...` instead of `src_wiki_...`.

**Solution**: You must explicitly set `label` in the `AppConfig` to match the legacy string value.

```python
from django.apps import AppConfig

class PIMConfig(AppConfig):
    name = "contextunity.commerce.pim"
    label = "src_api"  # PRESERVED LEGACY DB PREFIX
```

## 3. Tool Registration & Settings

*   **Federated Tools**: MCP sub-servers are no longer bundled. Instead, expose tools as plain async functions decorated with `@federated_tool(str)` from `contextunity.core.sdk.registry`. Let the consumer router handle transport.
*   **Configuration decoupling**: Shared packages (`packages/commerce`) must NEVER rely on `os.getenv` or `os.environ` for structural settings. All variables must be sourced either via explicitly documented parameters, or `getattr(settings, "...", ...)` when deployed as a Django App.

Failure to follow these protocols will break both integration downstream and `test-architecture` pipelines.
