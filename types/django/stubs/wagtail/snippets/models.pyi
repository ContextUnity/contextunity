"""Wagtail snippet registration."""

from collections.abc import Callable
from typing import overload

from django.db import models

@overload
def register_snippet[T: models.Model](
    registerable: type[T],
    viewset: object | None = None,
) -> type[T]: ...
@overload
def register_snippet(
    registerable: None = None,
    viewset: object | None = None,
) -> Callable[[type[models.Model]], type[models.Model]]: ...
def register_snippet(
    registerable: type[models.Model] | None = None,
    viewset: object | None = None,
) -> type[models.Model] | Callable[[type[models.Model]], type[models.Model]]: ...
