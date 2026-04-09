"""
Standard XLSX Transformer.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

from cu.core import get_context_unit_logger

from cu.commerce.harvester.base import BaseTransformer
from cu.commerce.harvester.registry import Registry
from cu.commerce.harvester.utils.common import clean_string, parse_decimal

logger = get_context_unit_logger(__name__)


@Registry.register_transformer("xlsx")
class XlsxTransformer(BaseTransformer):
    """
    Standard transformer for Excel files.

    Uses context.source_config['column_mapping'] to map columns.
    Expected mapping keys: sku, name, price, quantity, brand, category.
    """

    def transform(self, file_path: Path, **kwargs) -> Dict[str, Any]:
        try:
            import openpyxl
        except ImportError:
            raise ImportError("openpyxl is required for Excel processing")

        if not file_path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        # Get config from context (if available) or kwargs
        config = {}
        if self.context and hasattr(self.context, "config"):
            config = self.context.config

        # Mapping from DealerSource config
        # e.g. {"sku": "A", "name": "B"} or {"sku": "Артикул", "name": "Назва"}
        col_mapping = kwargs.get("column_mapping", {})
        if not col_mapping and config:
            col_mapping = config.get("column_mapping", {})

        skip_rows = kwargs.get("skip_rows", config.get("skip_rows", 0))
        currency = kwargs.get("currency", config.get("currency", "UAH"))

        logger.info(f"Transforming {file_path} with mapping: {col_mapping}")

        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        ws = wb.active  # logic for sheet selection can be extended

        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return {"items": [], "errors": ["Empty file"], "stats": {"total": 0}}

        rows = rows[skip_rows:]
        if not rows:
            return {"items": [], "errors": ["No data"], "stats": {"total": 0}}

        # Header detection logic (simplified)
        header = [clean_string(h).lower() for h in rows[0]]
        data_rows = rows[1:]

        # Resolve column indices
        col_indices = self._resolve_indices(header, col_mapping)
        if "sku" not in col_indices:
            return {
                "items": [],
                "errors": [f"SKU column not found. Header: {header}"],
                "stats": {},
            }

        items = []
        errors = []

        for idx, row in enumerate(data_rows, start=2 + skip_rows):
            try:
                item = self._process_row(row, col_indices, currency)
                if item:
                    items.append(item)
            except Exception as e:
                errors.append(f"Row {idx}: {e}")

        wb.close()

        return {
            "items": items,
            "errors": errors,
            "stats": {
                "total": len(data_rows),
                "processed": len(items),
                "errors": len(errors),
            },
        }

    def _resolve_indices(self, header: list, mapping: dict) -> dict:
        indices = {}
        for key, target in mapping.items():
            target_lower = str(target).lower()
            try:
                # Try explicit index
                if isinstance(target, int):
                    indices[key] = target
                # Try by name
                else:
                    indices[key] = header.index(target_lower)
            except ValueError:
                pass
        return indices

    def _process_row(self, row: tuple, indices: dict, currency: str) -> Optional[dict]:
        def get_val(k):
            idx = indices.get(k)
            if idx is not None and idx < len(row):
                return row[idx]
            return None

        sku = clean_string(get_val("sku"))
        if not sku:
            return None

        name = clean_string(get_val("name")) or sku
        price = parse_decimal(get_val("price"))
        quantity = parse_decimal(get_val("quantity"), default=0)

        return {
            "sku": sku,
            "name": name,
            "price_retail": price,
            "quantity": quantity,
            "currency": currency,
            "brand_name": clean_string(get_val("brand")),
            "category": clean_string(get_val("category")),
            "extra_attrs": {},
        }


def create_transformer(mapping: Dict[str, str]) -> XlsxTransformer:
    """
    Factory to create a configured XlsxTransformer.

    Args:
        mapping: Column mapping dict e.g. {"sku": "A", "price": "Price"}
    """

    @dataclass
    class SimpleContext:
        config: dict
        dealer_id: int = 0
        supplier_code: str = "manual"
        source_id: str = "manual"

    ctx = SimpleContext(config={"column_mapping": mapping})
    return XlsxTransformer(context=ctx)
