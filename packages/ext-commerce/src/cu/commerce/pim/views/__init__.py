"""
PIM Views — split by domain for maintainability.

All views are re-exported here so that urls.py imports remain clean:
    from . import views
    views.products_catalog_api(...)
"""

from .categories import (
    categories_api,
    categories_tree_api,
    categories_view,
    category_create_api,
    category_image_delete_api,
    category_image_upload_api,
    category_move_api,
    category_save_api,
)
from .common import (
    apply_smart_filtering,
    send_request,
    sidebar_view,
    stream_updates,
)
from .dealers import (
    dealer_detail_api,
    dealer_edit_view,
    dealers_api,
    dealers_list_view,
)
from .image_sync import (
    image_sync_dispatch_api,
    image_sync_status_api,
)
from .normalization import (
    normalization_api,
    normalization_rerun_api,
    normalization_save_api,
    normalization_view,
)
from .products import (
    generate_descriptions_api,
    products_attribute_assign_class_api,
    products_attribute_create_api,
    products_create_api,
    products_detail_api,
    products_enrich_api,
    products_image_delete_api,
    products_image_move_api,
    products_image_reorder_api,
    products_image_upload_api,
    products_image_url_upload_api,
    products_options_api,
    products_save_api,
    products_stock_link_api,
    products_stock_save_api,
    products_stock_search_api,
    products_sync_attributes_api,
    products_variant_add_api,
    products_variant_delete_api,
    products_view,
)
from .products import (
    products_api as products_catalog_api,
)
from .stock import (
    stock_api,
    stock_filters_api,
    stock_list_view,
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
    "products_create_api",
    "products_enrich_api",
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
    "generate_descriptions_api",
    # Image Sync
    "image_sync_status_api",
    "image_sync_dispatch_api",
    # Normalization
    "normalization_view",
    "normalization_api",
    "normalization_save_api",
    "normalization_rerun_api",
]
