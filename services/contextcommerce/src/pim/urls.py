from django.urls import path

from . import views
from .views import matcher

app_name = "pim"

urlpatterns = [
    # Common
    path("sidebar/", views.sidebar_view, name="sidebar"),
    path("send/", views.send_request, name="send_request"),
    path("updates/", views.stream_updates, name="stream_updates"),
    # Normalization (Gardener)
    path("normalization/", views.normalization_view, name="normalization"),
    path("normalization/api/", views.normalization_api, name="normalization_api"),
    path("normalization/api/save/", views.normalization_save_api, name="normalization_save_api"),
    path("normalization/api/rerun/", views.normalization_rerun_api, name="normalization_rerun_api"),
    # Stock (DealerProducts — supplier stock & prices)
    path("stock/", views.stock_list_view, name="stock"),
    path("stock/api/", views.stock_api, name="stock_api"),
    path("stock/api/filters/", views.stock_filters_api, name="stock_filters_api"),
    # Products PIM (Oscar Products — master catalog with variants & stock)
    path("products/", views.products_view, name="products"),
    path("products/api/", views.products_catalog_api, name="products_api"),
    path("products/api/create/", views.products_create_api, name="products_create_api"),
    path("products/api/enrich/", views.products_enrich_api, name="products_enrich_api"),
    path("products/api/<int:pk>/", views.products_detail_api, name="products_detail_api"),
    path("products/api/<int:pk>/save/", views.products_save_api, name="products_save_api"),
    path(
        "products/api/<int:pk>/images/upload/",
        views.products_image_upload_api,
        name="products_image_upload_api",
    ),
    path(
        "products/api/<int:pk>/images/upload-url/",
        views.products_image_url_upload_api,
        name="products_image_url_upload_api",
    ),
    path(
        "products/api/<int:pk>/images/delete/",
        views.products_image_delete_api,
        name="products_image_delete_api",
    ),
    path(
        "products/api/<int:pk>/images/reorder/",
        views.products_image_reorder_api,
        name="products_image_reorder_api",
    ),
    path("products/api/options/", views.products_options_api, name="products_options_api"),
    path(
        "products/api/attributes/create/",
        views.products_attribute_create_api,
        name="products_attribute_create_api",
    ),
    path(
        "products/api/attributes/assign-class/",
        views.products_attribute_assign_class_api,
        name="products_attribute_assign_class_api",
    ),
    path(
        "products/api/sync-attributes/",
        views.products_sync_attributes_api,
        name="products_sync_attributes_api",
    ),
    path(
        "products/api/<int:pk>/images/move/",
        views.products_image_move_api,
        name="products_image_move_api",
    ),
    path(
        "products/api/<int:pk>/variant/add/",
        views.products_variant_add_api,
        name="products_variant_add_api",
    ),
    path(
        "products/api/<int:pk>/variant/delete/",
        views.products_variant_delete_api,
        name="products_variant_delete_api",
    ),
    path(
        "products/api/stock-search/",
        views.products_stock_search_api,
        name="products_stock_search_api",
    ),
    path(
        "products/api/<int:pk>/stock-link/",
        views.products_stock_link_api,
        name="products_stock_link_api",
    ),
    path(
        "products/api/<int:pk>/stock-save/",
        views.products_stock_save_api,
        name="products_stock_save_api",
    ),
    # Categories PIM
    path("categories/", views.categories_view, name="categories"),
    path("categories/api/", views.categories_api, name="categories_api"),
    path("categories/api/tree/", views.categories_tree_api, name="categories_tree_api"),
    path("categories/api/create/", views.category_create_api, name="category_create_api"),
    path(
        "categories/api/<int:pk>/save/",
        views.category_save_api,
        name="category_save_api",
    ),
    path(
        "categories/api/<int:pk>/move/",
        views.category_move_api,
        name="category_move_api",
    ),
    path(
        "categories/api/<int:pk>/image/upload/",
        views.category_image_upload_api,
        name="category_image_upload_api",
    ),
    path(
        "categories/api/<int:pk>/image/delete/",
        views.category_image_delete_api,
        name="category_image_delete_api",
    ),
    # Dealers
    path("dealers/", views.dealers_list_view, name="dealers_list"),
    path("dealers/api/", views.dealers_api, name="dealers_api"),
    path("dealers/<str:code>/", views.dealer_edit_view, name="dealer_edit"),
    path("dealers/<str:code>/api/", views.dealer_detail_api, name="dealer_detail_api"),
    # Image Sync (background tasks)
    path("images/api/status/", views.image_sync_status_api, name="image_sync_status_api"),
    path("images/api/dispatch/", views.image_sync_dispatch_api, name="image_sync_dispatch_api"),
    # AI Matcher (Human-In-The-Loop)
    path("matcher/", matcher.matcher_view, name="matcher_view"),
    path("matcher/api/pending/", matcher.pending_matches_api, name="matcher_pending_api"),
    path("matcher/api/approve/", matcher.approve_matches_api, name="matcher_approve_api"),
    path("matcher/api/reject/", matcher.reject_matches_api, name="matcher_reject_api"),
    path("matcher/api/wrong/", matcher.wrong_match_api, name="matcher_wrong_match_api"),
    path("matcher/api/assign/", matcher.manual_assign_api, name="matcher_assign_api"),
    path("matcher/api/dispatch/", matcher.dispatch_workflow_api, name="matcher_dispatch_api"),
    path("matcher/api/run_stage/", matcher.run_stage_api, name="matcher_run_stage_api"),
    path("matcher/api/stats/", matcher.matcher_stats_api, name="matcher_stats_api"),
    path("matcher/api/progress/", matcher.matcher_progress_api, name="matcher_progress_api"),
    path("matcher/api/progress/clear/", matcher.matcher_progress_clear_api, name="matcher_progress_clear_api"),
    path("matcher/api/progress/abort/", matcher.matcher_progress_abort_api, name="matcher_progress_abort_api"),
]
