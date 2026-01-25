from django.urls import path
from . import views

app_name = "editor_ui"

urlpatterns = [
    path("sidebar/", views.sidebar_view, name="sidebar"),
    path("send/", views.send_request, name="send_request"),
    path("updates/", views.stream_updates, name="stream_updates"),
]
