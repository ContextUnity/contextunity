"""
Harvester Transformers Package.

Available transformers:
- XlsxTransformer: Standard Excel (.xlsx) transformer
- create_transformer: Factory for quick transformer creation

Usage:
    from cu.commerce.harvester.transformers import XlsxTransformer, create_transformer

    # Option 1: Create with explicit columns
    transformer = XlsxTransformer(
        sku_column="Артикул",
        name_column="Назва",
        price_column="РРЦ",
    )

    # Option 2: Use factory with mapping dict
    transformer = create_transformer({
        "sku": "Артикул",
        "name": "Назва товару",
        "price": "РРЦ",
        "quantity": "Залишок",
    })

    result = transformer.transform(Path("import/data.xlsx"))
"""

from .xlsx_transformer import XlsxTransformer, create_transformer
from .yml_transformer import YmlTransformer

__all__ = ["XlsxTransformer", "create_transformer", "YmlTransformer"]
