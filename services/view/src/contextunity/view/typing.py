"""Local Django request types and dashboard boundary aliases for ContextView."""

from typing import TYPE_CHECKING, Generic, Protocol, Self, TypeVar

from contextunity.core.types import JsonDict
from django.contrib import admin
from django.db import models
from django.http import HttpRequest

_ModelT = TypeVar("_ModelT", bound=models.Model, default=models.Model)


if TYPE_CHECKING:

    class TypedModelAdmin(admin.ModelAdmin[_ModelT], Generic[_ModelT]):
        """Pyright-only: Django ``ModelAdmin`` is not subscriptable at runtime."""

else:

    class TypedModelAdmin(admin.ModelAdmin):
        """``ModelAdmin`` base with runtime ``[Model]`` subscript support."""

        @classmethod
        def __class_getitem__(cls, item: object) -> type[Self]:
            _ = item
            return cls


class PermissionUser(Protocol):
    """Minimal user surface for permission checks in views."""

    def has_perm(self, perm: str) -> bool: ...


class AuthenticatedHttpRequest(HttpRequest):
    """HttpRequest with an authenticated user (staff_member_required)."""


# Django render() contexts may include ORM rows, QuerySets, and callables — not JsonDict.
TemplateContext = dict[str, object]

__all__ = [
    "AuthenticatedHttpRequest",
    "JsonDict",
    "PermissionUser",
    "TemplateContext",
    "TypedModelAdmin",
]
