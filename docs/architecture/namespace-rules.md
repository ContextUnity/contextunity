# ContextUnity Namespace Rules & Naming Conventions

This document describes the naming conventions, packaging, and database rules for PEP 420 namespaces and Django application configurations across ContextUnity.

## 1. Naming Conventions

*   **Internal Python Name**: All services and packages must use the `contextunity.*` namespace (e.g., `contextunity.core`, `contextunity.commerce.api`, `contextunity.forge.dashboard`).
    *   **Prohibited**: Standalone names like `commerce`, `core`, `src.tasks`, `src.mcp`.
*   **PyPI Package Name**: All build artifacts published to PyPI must use the `contextunity-*` prefix (e.g., `contextunity-core`, `contextunity-commerce`).
    *   **Prohibited**: `contextunity.core` or other dotted variants as packaging names.
*   **Django App Names**: Any AppConfig must define `name` strictly matching its python path: `name = 'contextunity.commerce.pim'`.

## 2. Django Migration & Database Schema Protection

When migrating legacy apps (which were formerly standalone services) to the `contextunity.*` namespace, the *database tables must not be implicitly renamed*.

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
*   **Configuration Decoupling**: Shared packages (`packages/commerce`) must NEVER rely on `os.getenv` or `os.environ` for structural settings. All variables must be sourced either via explicitly documented parameters, or `getattr(settings, "...", ...)` when deployed as a Django App.

Failure to follow these protocols will break both integration downstream and `test-architecture` pipelines.
