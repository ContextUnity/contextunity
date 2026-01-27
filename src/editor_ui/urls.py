from django.urls import path
from . import views

app_name = "editor_ui"

urlpatterns = [
    # Existing AG-UI endpoints
    path("sidebar/", views.sidebar_view, name="sidebar"),
    path("send/", views.send_request, name="send_request"),
    path("updates/", views.stream_updates, name="stream_updates"),
    # PIM Dashboard
    path("products/", views.products_list_view, name="products_list"),
    path("products/api/", views.products_api, name="products_api"),
    path(
        "products/api/filters/", views.products_filters_api, name="products_filters_api"
    ),
    # Dealers Editor
    path("dealers/", views.dealers_list_view, name="dealers_list"),
    path("dealers/api/", views.dealers_api, name="dealers_api"),
    path("dealers/<str:code>/", views.dealer_edit_view, name="dealer_edit"),
    path("dealers/<str:code>/api/", views.dealer_detail_api, name="dealer_detail_api"),
]
