"""Wagtail core page and site models (minimal commerce surface)."""

from typing import ClassVar, Self

from django.db import models
from django.db.models.manager import Manager
from django.db.models.query import QuerySet
from django.http import HttpRequest
from wagtail.admin.panels import Panel

class PageQuerySet(QuerySet["Page"]):
    def live(self) -> Self: ...
    def specific(self) -> QuerySet[Page]: ...

class PageManager(Manager["Page"]):
    def get_queryset(self) -> PageQuerySet: ...

class Revision:
    def publish(
        self,
        user: object | None = None,
        *,
        changed: bool = True,
        log_action: bool = True,
        previous_revision: object | None = None,
        skip_permission_checks: bool = False,
    ) -> Page: ...

class Page(models.Model):
    class Meta:
        abstract: bool

    id: int
    pk: int
    title: str
    slug: str
    url: str
    live: bool
    url_path: str
    depth: int
    path: str
    numchild: int
    locale_id: int
    content_type_id: int

    content_panels: ClassVar[list[Panel]]
    search_fields: ClassVar[list[object]]
    subpage_types: ClassVar[list[str]]
    parent_page_types: ClassVar[list[str]]
    max_count: ClassVar[int | None]

    objects: ClassVar[PageManager]

    def get_context(self, request: HttpRequest, *args: object, **kwargs: object) -> dict[str, object]: ...
    def get_children(self) -> PageQuerySet: ...
    def get_parent(self) -> Page | None: ...
    def get_url(self, request: HttpRequest | None = None) -> str | None: ...
    def serve(self, request: HttpRequest, *args: object, **kwargs: object) -> object: ...
    def add_child(self, *, instance: Page, **kwargs: object) -> Page: ...
    def save_revision(
        self,
        user: object | None = None,
        *,
        approved_go_live_at: object | None = None,
        changed: bool = True,
        log_action: bool = False,
        previous_revision: object | None = None,
        clean: bool = True,
        overwrite_revision: object | None = None,
    ) -> Revision: ...

class Site(models.Model):
    hostname: str
    port: int
    is_default_site: bool
    root_page_id: int

    objects: ClassVar[Manager[Site]]

    @classmethod
    def find_for_request(cls, request: HttpRequest) -> Site | None: ...
