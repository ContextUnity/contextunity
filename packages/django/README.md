---
title: "ContextUnity Django Integration"
doc_type: guide
---

# ContextUnity Django Integration

`contextunity-django` installs the typed `contextunity.django` integration for
Django hosts. The package resolves the manifest from `CU_MANIFEST_PATH` when
configured and otherwise from Django `BASE_DIR`.

> **Canonical architecture & invariants:** [Core contracts](../../docs/architecture/core-contracts.md), [Security model](../../docs/architecture/security-model.md).

## Key Entrypoints

| Symbol | Role |
|---|---|
| [`ContextUnityConfig`](src/contextunity/django/apps.py) | Django `AppConfig` registration |
| [`contextunity_client`](src/contextunity/django/client.py) | Request-authenticated `ContextUnityClient` factory verifying bearer project binding |
| [`configured_base_dir`](src/contextunity/django/client.py) | Optional Django `BASE_DIR` resolver |

Install `contextunity-django` in the Django host and add
`contextunity.django.apps.ContextUnityConfig` to `INSTALLED_APPS`. A Django
request client verifies the serialized signed `Authorization: Bearer …`
credential against the manifest's project id before sending Router calls:

```python
from contextunity.django import contextunity_client


async def assistant_view(request):
    client = contextunity_client(request=request)
    result = await client.execute_agent("assistant", {"question": "Hello"})
    ...
```

For ASGI, wrap the host application. The integration starts the SDK runtime, forwards
lifespan events to an application that supports them, and passes other scopes through:

```python
from django.core.asgi import get_asgi_application
from contextunity.django.asgi import ContextUnityASGILifespan

application = ContextUnityASGILifespan(get_asgi_application())
```

An application that returns or raises before it reads or sends a lifespan event, such as
Django's own, is served without lifespan. An application that takes part must read
`lifespan.startup` before it answers it, and must answer `lifespan.shutdown`. An answer
before the read, or no answer, makes that phase fail.

For Gunicorn WSGI deployments, register the integration's post-fork and worker
exit hooks in the existing Gunicorn configuration:

```python
from contextunity.django.wsgi import post_worker_init as contextunity_post_worker_init
from contextunity.django.wsgi import worker_exit as contextunity_worker_exit

post_worker_init = contextunity_post_worker_init
worker_exit = contextunity_worker_exit
```

The ASGI lifespan startup and WSGI post-fork hooks initialize one process-local
SDK runtime and reusable Router transport per manifest identity. Shutdown hooks
close those transports with a bounded wait; an unfinished close sends
`lifespan.shutdown.failed` or raises `RuntimeError` from `worker_exit`. The prepared
manifest is cached until shutdown or a change of `CU_MANIFEST_PATH`, resolved `BASE_DIR`
(when `CU_MANIFEST_PATH` is unset), the Router URL, or a manifest symlink target, so restart the process after you
edit the manifest. The legacy
`contextunity.core.sdk.bootstrap.bootstrap_django()` entrypoint remains
available for projects that register tools during bootstrap.

## Federated Tools Runtime (MCP & CLI)

`contextunity.django.tools` (re-exported from `contextunity.django`) provides a
zero-extra-dependency runtime for `FederatedToolkit` discovery, schema
derivation, sync/async dispatch, MCP JSON-RPC 2.0 (`2025-03-26`) serving, and
operator CLIs. It shares one `ToolRegistry` and `ToolDispatcher` across ERP,
Commerce, and host Django projects (such as `traverse-pim` or `pegasus`).

| Export | Module | Purpose |
|---|---|---|
| `ToolRegistry`, `ToolSpec`, `RegisteredTool`, `bind_input` | `tools.registry` | Instance-scoped discovery, Pydantic/signature JSON Schema derivation, duplicate fail-closed |
| `ToolDispatcher` | `tools.dispatcher` | Sync/async tool execution with `FederatedToolCallContext` |
| `McpJsonRpcServer`, `MCP_PROTOCOL_VERSION` | `tools.mcp_server` | Stdio, `ThreadingHTTPServer`, and pure ASGI 3 MCP server (`resources`/`prompts` hooks) |
| `is_valid_bearer_token`, `is_mcp_request_authorized`, `is_mcp_request_authorized_sync`, `is_staff_session_authorized`, `is_staff_session_authorized_sync`, `extract_cookie_value`, `session_cookie_name` | `tools.auth` | `CU_DJANGO_MCP_BEARER` Bearer/Token and staff/superuser session credential checks of the built-in verifier, also for standalone use; request guards live in the MCP HTTP/ASGI transport |
| `run_django_tools_cli`, `STANDARD_TOOL_SUBCOMMANDS`, `load_json_arguments`, `render_ascii_table`, `format_envelope_table` | `tools.cli` | Standalone host CLI wrapper and formatting helpers |

### Django Settings

Configure tool discovery and MCP HTTP authentication in Django settings:

```python
INSTALLED_APPS = [
    ...,
    "contextunity.django.apps.ContextUnityConfig",
]

# Dotted paths to FederatedToolkit subclasses (duplicate tool names fail closed)
CONTEXTUNITY_TOOLKITS = [
    "my_erp.toolkits.ErpToolkit",
    "my_commerce.toolkits.CommerceToolkit",
]

# Optional dotted paths to skip during discovery
CONTEXTUNITY_EXCLUDED_TOOLKITS = []

# Dedicated bearer token of the built-in MCP verifier (falls back to the CU_DJANGO_MCP_BEARER env var).
# A value equal to settings.SECRET_KEY is rejected; CU_PROJECT_SECRET is never read.
CU_DJANGO_MCP_BEARER = "..."
```

The exported bearer helpers load the settings that `DJANGO_SETTINGS_MODULE` declares before they read the
environment, and accept no bearer when the settings cannot be loaded. Without declared settings they use the
environment variable. The HTTP and ASGI transports always need Django settings.

### Authoring a Domain `FederatedToolkit`

Any extension or host project exposes domain operations to both `manage.py cu_tools`
and `McpJsonRpcServer` by subclassing `FederatedToolkit` with `@tool(...)` and
optional `@bind_input(PydanticModel)` for strict JSON Schema derivation:

```python
from pydantic import BaseModel, ConfigDict
from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
from contextunity.core.sdk.toolkit import FederatedToolkit, tool
from contextunity.core.types import JsonDict
from contextunity.django import bind_input


class AuditInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category_id: int


class StoreAuditTools(FederatedToolkit):
    @tool("audit_store_category")
    @bind_input(AuditInput)
    async def audit_store_category(self, ctx: FederatedToolCallContext, *, category_id: int) -> JsonDict:
        return {"ok": True, "tenant": ctx.caller_tenant, "category_id": category_id}
```

Register `"my_app.mcp.StoreAuditTools"` in `CONTEXTUNITY_TOOLKITS` and it is
immediately available in `cu_tools list`, `cu_tools schema`, `cu_tools call`,
and `cu_tools mcp`.

A tool returns a JSON object with a boolean `ok`. `cu_tools call` exits with an error and MCP sets
`isError` when `ok` is `False`. A missing or non-boolean `ok`, or a value that is not strict JSON, is
an error: `cu_tools call` raises `CommandError` and MCP answers `-32603`.

`ToolDispatcher` creates one toolkit instance per call and raises `ValueError` for a toolkit
declared with `stateful=True`; `cu_tools call`, `cu_tools mcp`, and `McpJsonRpcServer` use this dispatcher. MCP and
`invoke_async` run synchronous tools in the thread-sensitive `sync_to_async` thread, so these tools can use the
Django ORM.

### Management Command (`cu_tools`)

```bash
python manage.py cu_tools list --format table
python manage.py cu_tools list --toolkit ErpToolkit --json
python manage.py cu_tools schema erp_list_orders
python manage.py cu_tools call erp_list_orders --json '{"limit": 10}' --tenant acme --user op-1
python manage.py cu_tools call erp_list_orders --file args.json --format table
python manage.py cu_tools mcp --transport stdio --tenant acme --user op-1
python manage.py cu_tools mcp --transport http --host 127.0.0.1 --port 8765 --mount-path /mcp
```

### Standalone CLI Wrapper (ERP / Commerce / Host Projects)

Extension packages and host apps wrap `run_django_tools_cli` to expose standard
`list`, `schema`, `call`, and `mcp` commands alongside project-specific commands
(bootstrapping Django fail-closed when `DJANGO_SETTINGS_MODULE` is unset):

```python
from contextunity.django import run_django_tools_cli


def main() -> int:
    return run_django_tools_cli(
        prog="erp-cli",
        extra_subcommands={"sync": ("erp_sync_command", "--full")},
    )
```

### MCP Server & HTTP/ASGI Authentication

`GET /health` is unauthenticated and reports the server name and tool count.
`POST <mount_path>` applies these checks in order before any tool runs:

| Check | Requirement | Failure |
|---|---|---|
| Host | Actual `Host` in `ALLOWED_HOSTS`, or loopback when empty; `X-Forwarded-Host` is ignored | `403` |
| Origin | `Origin` absent, same-origin, or in `CSRF_TRUSTED_ORIGINS`; `Sec-Fetch-Site` absent, `same-origin`, `same-site`, or `none` | `403` |
| Content type | `Content-Type: application/json`, parameters allowed | `415` |
| Credentials (built-in verifier) | `Authorization: Bearer <CU_DJANGO_MCP_BEARER>` (or `Token`), or an active staff/superuser session cookie (database-backed sessions) with an `X-CSRFToken` header matching the Django CSRF secret | `401`; `403` for CSRF |

Repeated singleton guard headers (`Host`, `Sec-Fetch-Site`, `Origin`, `Content-Type`,
`Authorization`, `CSRF_HEADER_NAME`, `Referer`, `SECURE_PROXY_SSL_HEADER`, or `X-Forwarded-Port`
when `USE_X_FORWARDED_PORT=True`) fail closed at the check that reads them. The CSRF secret is the
CSRF cookie, or the session entry when `CSRF_USE_SESSIONS=True`; `CSRF_HEADER_NAME` renames
`X-CSRFToken`. Over HTTPS, a session-cookie request without `Origin` also needs a matching HTTPS
`Referer` (`403`); bearer requests do not. If the ASGI server takes `https` from proxy headers but
reports its backend port, set `USE_X_FORWARDED_PORT=True` and make the proxy send `X-Forwarded-Port`; otherwise the
`Referer` check against `CSRF_COOKIE_DOMAIN` (or `SESSION_COOKIE_DOMAIN` with `CSRF_USE_SESSIONS=True`)
expects the backend port and answers `403`. A rejected `Authorization` header never falls back to
the session cookie, and a verifier that raises yields `401`. `cu_tools mcp --no-auth` and
`require_auth=False` serve loopback only: a non-loopback bind host is a startup error, and the
ASGI app answers `403` to non-loopback clients. Pass `auth_verifier=` to `McpJsonRpcServer` to
replace the built-in verifier, for example with signed project-bound token verification. It alone decides
which credentials to accept, without `CU_DJANGO_MCP_BEARER`; the other checks still apply, and an `Authorization`
header that carries `settings.SECRET_KEY` gets `401` before any verifier runs. The verifier is a synchronous
callable and must return `True` to admit a request; every other result, such as the coroutine of an async function,
gets `401`. To reuse the built-in policy, pass `is_mcp_request_authorized_sync`, not its async twin.

`max_body_bytes` (default 1 MiB) bounds each request: HTTP answers `413`, and stdio answers
`-32600` and continues with the next line. HTTP answers `400` to an invalid `Content-Length`, and a
body that does not match its declared length is never parsed; the threaded server also refuses `Transfer-Encoding`. Unexpected tool, resource, and prompt errors are
logged and answered with a redacted `-32603`. `cu_tools call` accepts up to 1 MiB of arguments.

```python
from contextunity.django import McpJsonRpcServer, ToolRegistry

registry = ToolRegistry.from_django_settings()
mcp_server = McpJsonRpcServer(registry, tenant="acme", user_id="service")

# Stdio transport (stdin/stdout JSON-RPC 2.0)
mcp_server.serve_stdio()

# Pure ASGI 3 app for mounting inside a host ASGI router
mcp_asgi_app = mcp_server.as_asgi_app(require_auth=True, mount_path="/mcp")
```
