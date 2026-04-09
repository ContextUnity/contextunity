from django.urls import path

from .views import save_grid_settings

app_name = "contextgrid"

urlpatterns = [
    path("api/contextgrid/save/", save_grid_settings, name="save_grid_settings"),
]
