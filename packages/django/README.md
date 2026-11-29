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

For ASGI, wrap the standard Django application so the integration consumes the
lifespan scope while passing HTTP scopes to Django:

```python
from django.core.asgi import get_asgi_application
from contextunity.django.asgi import ContextUnityASGILifespan

application = ContextUnityASGILifespan(get_asgi_application())
```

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
close those transports with a bounded wait. The legacy
`contextunity.core.sdk.bootstrap.bootstrap_django()` entrypoint remains
available for projects that register tools during bootstrap.
