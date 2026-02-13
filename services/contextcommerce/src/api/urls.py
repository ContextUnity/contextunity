"""API URL configuration.

Endpoints:
- /api/ai/enrich-product/<pk>/ - AI product enrichment with HTMX OOB response
- /api/ai/product-panel/<pk>/ - AI sidebar enrichment status fragment
- /api/ai/product-chat/<pk>/ - AI chat + SSE streaming for quick actions
"""

from django.urls import path

from .views.ai_enrich import AIEnrichProductView
from .views.ai_panel import ProductAIPanelView, ProductAIChatView

app_name = "api"

urlpatterns = [
    path(
        "ai/enrich-product/<int:pk>/",
        AIEnrichProductView.as_view(),
        name="enrich-product",
    ),
    path(
        "ai/product-panel/<int:pk>/", ProductAIPanelView.as_view(), name="product-panel"
    ),
    path("ai/product-chat/<int:pk>/", ProductAIChatView.as_view(), name="product-chat"),
]
