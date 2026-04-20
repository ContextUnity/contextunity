"""Dashboard URLs."""

from django.contrib.admin.views.decorators import staff_member_required
from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.index, name="index"),
    path("agents/", views.agents_list, name="agents_list"),
    path("agents/<int:pk>/", views.agent_detail, name="agent_detail"),
    path("agents/hierarchy/", views.agent_hierarchy, name="agent_hierarchy"),
    path(
        "agents/hierarchy/<str:trace_id>/",
        views.agent_hierarchy,
        name="agent_hierarchy_trace",
    ),
    path("events/", views.events_search, name="events_search"),
    path("events/<str:event_id>/", views.event_detail, name="event_detail"),
    path("memory/", views.memory_stats, name="memory_stats"),
    path("memory/events/", views.memory_events, name="memory_events"),
    path("traces/", views.traces_search, name="traces_search"),
    path("traces/<str:trace_id>/", views.trace_detail, name="trace_detail"),
    path("api/chart-data/", views.chart_data, name="chart_data"),
]

# Enforce staff_member_required for all dashboard routes
for url_pattern in urlpatterns:
    url_pattern.callback = staff_member_required(url_pattern.callback)
