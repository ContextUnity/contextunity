"""Canonical Django host typing — copy to each client as ``<app>/typing.py``.

Clients:
- ``extensions/commerce/src/contextunity/commerce/typing.py`` (commerce adds ``HttpRequestWithBody``)
- ``projects/nszu/src/dashboard/typing.py``
- ``services/view/src/contextunity/view/typing.py``

Keep files in sync with this template. Do not import from ``types/django`` at runtime.
"""

from typing import Protocol

from contextunity.core.types import JsonDict
from django.http import QueryDict


class PermissionUser(Protocol):
    """Minimal user surface for permission checks in views."""

    def has_perm(self, perm: str) -> bool: ...


class AuthenticatedHttpRequest(Protocol):
    """Request with an authenticated user and query params."""

    user: PermissionUser
    GET: QueryDict


# Django render() contexts may include ORM rows, QuerySets, and callables — not JsonDict.
TemplateContext = dict[str, object]

__all__ = [
    "AuthenticatedHttpRequest",
    "JsonDict",
    "PermissionUser",
    "TemplateContext",
]
