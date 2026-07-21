# Namespace and package rules

## Python and distributions

- Runtime modules use the `contextunity.*` namespace, for example
  `contextunity.core`, `contextunity.router`, and `contextunity.commerce`.
- Distribution names use the `contextunity-*` prefix; distribution names and
  import namespaces are not interchangeable.
- Avoid top-level imports such as `core`, `commerce`, `src.tasks`, or `src.mcp`.
- Core packages/services do not import optional extensions.

## Django applications

An AppConfig `name` is its full Python path. A legacy application may retain an
explicit `label` when migrations and existing tables depend on that app label:

```python
from django.apps import AppConfig


class ApiConfig(AppConfig):
    name = "contextunity.commerce.api"
    label = "src_api"  # preserved migration identity
```

Do not change an established label without a migration plan and database
compatibility tests. New apps should use a stable, non-conflicting label and
must not copy a legacy label merely for visual consistency.

## Tools and settings

Extensions expose federated capabilities through the current Core SDK toolkit
contract (`FederatedToolkit` and `@tool`) and manifest registration. Do not
create a parallel MCP transport inside a platform package unless the product
interface explicitly requires it.

Reusable libraries accept typed parameters/config. Django extensions may read
the owning project's Django settings at the application boundary. Structural
configuration must not be scattered through direct `os.getenv` calls in domain
modules.

Namespace changes require import, packaging, entrypoint, AppConfig, migration,
generated API, and architecture-conformance verification.
