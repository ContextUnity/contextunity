from .attributes import (
    products_attribute_assign_class_api,
    products_attribute_create_api,
    products_options_api,
    products_sync_attributes_api,
)
from .catalog import (
    products_api,
    products_view,
)
from .crud import (
    products_create_api,
    products_save_api,
)
from .detail import products_detail_api
from .enrich import (
    generate_descriptions_api,
    products_enrich_api,
)
from .images import (
    products_image_delete_api,
    products_image_move_api,
    products_image_reorder_api,
    products_image_upload_api,
    products_image_url_upload_api,
)
from .stock import (
    products_stock_link_api,
    products_stock_save_api,
    products_stock_search_api,
)
from .variants import (
    products_variant_add_api,
    products_variant_delete_api,
)

__all__ = [
    "products_view",
    "products_api",
    "products_detail_api",
    "products_save_api",
    "products_create_api",
    "products_enrich_api",
    "generate_descriptions_api",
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
