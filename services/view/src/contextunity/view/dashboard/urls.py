"""Dashboard URLs."""

from __future__ import annotations

import importlib
from typing import Protocol

from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponse, JsonResponse
from django.urls import path

from contextunity.view.typing import AuthenticatedHttpRequest

from . import views

_V = "contextunity.view.dashboard.views"


class DashboardPageView(Protocol):
    def __call__(self, request: AuthenticatedHttpRequest, /) -> HttpResponse: ...


class DashboardEventDetailView(Protocol):
    def __call__(
        self,
        request: AuthenticatedHttpRequest,
        event_id: str,
        /,
    ) -> HttpResponse: ...


class DashboardJsonView(Protocol):
    def __call__(self, request: AuthenticatedHttpRequest, /) -> JsonResponse: ...


def _view_attr(module: str, name: str) -> object:
    mod = importlib.import_module(module)
    return object.__getattribute__(mod, name)


def _bind_page(module: str, name: str) -> DashboardPageView:
    view_obj = _view_attr(module, name)

    def wrapped(request: AuthenticatedHttpRequest) -> HttpResponse:
        if not callable(view_obj):
            raise TypeError(f"{module}.{name} is not callable")
        result = view_obj(request)
        if not isinstance(result, HttpResponse):
            raise TypeError(f"{module}.{name} must return HttpResponse")
        return result

    return wrapped


def _bind_event_detail(module: str, name: str) -> DashboardEventDetailView:
    view_obj = _view_attr(module, name)

    def wrapped(request: AuthenticatedHttpRequest, event_id: str) -> HttpResponse:
        if not callable(view_obj):
            raise TypeError(f"{module}.{name} is not callable")
        result = view_obj(request, event_id)
        if not isinstance(result, HttpResponse):
            raise TypeError(f"{module}.{name} must return HttpResponse")
        return result

    return wrapped


def _bind_json(module: str, name: str) -> DashboardJsonView:
    view_obj = _view_attr(module, name)

    def wrapped(request: AuthenticatedHttpRequest) -> JsonResponse:
        if not callable(view_obj):
            raise TypeError(f"{module}.{name} is not callable")
        result = view_obj(request)
        if not isinstance(result, JsonResponse):
            raise TypeError(f"{module}.{name} must return JsonResponse")
        return result

    return wrapped


app_name = "dashboard"

urlpatterns = [
    path("", _bind_page(_V, "index"), name="index"),
    path("agents/", views.agents_list, name="agents_list"),
    path("agents/<int:pk>/", views.agent_detail, name="agent_detail"),
    path("agents/hierarchy/", views.agent_hierarchy, name="agent_hierarchy"),
    path(
        "agents/hierarchy/<str:trace_id>/",
        views.agent_hierarchy,
        name="agent_hierarchy_trace",
    ),
    path("events/", _bind_page(_V, "events_search"), name="events_search"),
    path(
        "events/<str:event_id>/",
        _bind_event_detail(_V, "event_detail"),
        name="event_detail",
    ),
    path("memory/", _bind_page(_V, "memory_stats"), name="memory_stats"),
    path("memory/events/", _bind_page(_V, "memory_events"), name="memory_events"),
    path("traces/", _bind_page(_V, "traces_search"), name="traces_search"),
    path("traces/<str:trace_id>/", views.trace_detail, name="trace_detail"),
    path("api/chart-data/", _bind_json(_V, "chart_data"), name="chart_data"),
]

# Enforce staff_member_required for all dashboard routes
for url_pattern in urlpatterns:
    url_pattern.callback = staff_member_required(url_pattern.callback)
