"""
PIM Views — split by domain for maintainability.

All views are re-exported here so that urls.py imports remain clean:
    from . import views
    views.products_catalog_api(...)
"""

from .common import (
    sidebar_view,
    apply_smart_filtering,
    send_request,
    stream_updates,
)

from .stock import (
    stock_list_view,
    stock_api,
    stock_filters_api,
)

from .categories import (
    categories_view,
    categories_api,
    categories_tree_api,
    category_save_api,
    category_create_api,
    category_move_api,
    category_image_upload_api,
    category_image_delete_api,
)

from .dealers import (
    dealers_list_view,
    dealers_api,
    dealer_edit_view,
    dealer_detail_api,
)

from .products import (
    products_view,
    products_api as products_catalog_api,
    products_detail_api,
    products_save_api,
    products_image_upload_api,
    products_image_url_upload_api,
    products_image_delete_api,
    products_image_reorder_api,
    products_image_move_api,
    products_options_api,
    products_attribute_create_api,
    products_attribute_assign_class_api,
    products_sync_attributes_api,
    products_variant_add_api,
    products_variant_delete_api,
    products_stock_search_api,
    products_stock_link_api,
    products_stock_save_api,
)

__all__ = [
    # Common
    "sidebar_view",
    "apply_smart_filtering",
    "send_request",
    "stream_updates",
    # Stock (DealerProducts)
    "stock_list_view",
    "stock_api",
    "stock_filters_api",
    # Categories
    "categories_view",
    "categories_api",
    "categories_tree_api",
    "category_save_api",
    "category_create_api",
    "category_move_api",
    "category_image_upload_api",
    "category_image_delete_api",
    # Dealers
    "dealers_list_view",
    "dealers_api",
    "dealer_edit_view",
    "dealer_detail_api",
    # Products (Oscar catalog)
    "products_view",
    "products_catalog_api",
    "products_detail_api",
    "products_save_api",
    "products_image_upload_api",
    "products_image_url_upload_api",
    "products_image_delete_api",
    "products_image_reorder_api",
    "products_image_move_api",
    "products_options_api",
    "products_attribute_create_api",
    "products_attribute_assign_class_api",
    "products_sync_attributes_api",
    "products_variant_add_api",
    "products_variant_delete_api",
    "products_stock_search_api",
    "products_stock_link_api",
    "products_stock_save_api",
]
