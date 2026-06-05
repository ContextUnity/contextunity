"""Wagtail site settings."""

from collections.abc import Callable

from django.db import models

class BaseSiteSetting(models.Model):
    class Meta:
        abstract: bool

    @classmethod
    def for_site(cls, site: object) -> BaseSiteSetting: ...

def register_setting(
    model: type[models.Model] | None = None,
    *,
    icon: str = ...,
    **kwargs: object,
) -> Callable[[type[models.Model]], type[models.Model]] | type[models.Model]: ...
