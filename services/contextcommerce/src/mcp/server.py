#!/usr/bin/env python
"""
ContextCommerce MCP Server — Product Catalog Operations.

Exposes Oscar products, supplier products, matching, and enrichment
tools via the Model Context Protocol (MCP) for AI assistants.

Usage (stdio — for Cursor/Antigravity/Claude Desktop):
    uv run python -m src.mcp.server

    # Or via mise:
    mise run mcp

Usage (SSE — for web clients):
    uv run python -m src.mcp.server --sse --port 8100

    # Or via mise:
    mise run mcp:sse
"""

from __future__ import annotations

import sys

# Bootstrap Django BEFORE any model imports
from src.mcp.django_setup import setup_django

setup_django()

from fastmcp import FastMCP  # noqa: E402

# Create the MCP server
mcp = FastMCP(
    "ContextCommerce",
    instructions=(
        "ContextCommerce PIM — Product Information Management for external commerce projects.\n\n"
        "## Available Tools\n\n"
        "### Products (tag: products)\n"
        "- `search_products` — Search Oscar catalogue products by name, brand, category, structure, stock\n"
        "- `get_product` — Full product detail with variants, stock, linked suppliers, images, attributes\n"
        "- `update_product` — Edit product title, description, UPC, visibility\n"
        "- `update_product_price` — Update price, sale_price, stock quantity\n"
        "- `get_catalog_stats` — Overall catalog statistics dashboard\n\n"
        "### Suppliers (tag: suppliers)\n"
        "- `search_dealer_products` — Search supplier inventory with multi-field filters\n"
        "- `get_dealer_product` — Full supplier product detail with enrichment data\n"
        "- `list_dealers` — All suppliers with product counts and match rates\n"
        "- `list_unmatched_products` — Supplier products not yet linked to Oscar\n\n"
        "### Matching (tag: matching)\n"
        "- `find_match_candidates` — Find Oscar products that could match a supplier product\n"
        "- `link_products` — Link supplier → Oscar product (with price/stock sync)\n"
        "- `unlink_product` — Remove a link\n"
        "- `bulk_link_products` — Link multiple products at once\n\n"
        "### Enrichment (tag: enrichment)\n"
        "- `get_enrichment_status` — Check enrichment status of a supplier product\n"
        "- `list_enrichment_queue` — Products pending enrichment\n"
        "- `enrich_product_description` — Generate product description via LLM\n"
        "- `get_taxonomy_tree` — Browse category hierarchy\n\n"
        "## Data Model\n"
        "- **DealerProduct** (suppliers/harvester) = raw product data from 15+ suppliers (~50k records)\n"
        "- **Oscar Product** (catalogue) = canonical products (~9k records), PARENT/CHILD variant structure\n"
        "- **Linking**: DealerProduct.canonical_product → Oscar Product (many-to-one)\n"
        "- **Pricing**: DealerProduct has price_retail_uah/price_sale_uah; Oscar has StockRecord.price + Product.sale_price\n"
        "- **Categories**: treebeard tree structure with Category model\n"
        "- **Brands**: harvester.Brand + wiki.Brand (linked via FK)\n"
    ),
)

# Register tool modules
from src.mcp.tools import enrichment, matching, products, suppliers  # noqa: E402

products.register(mcp)
suppliers.register(mcp)
matching.register(mcp)
enrichment.register(mcp)


if __name__ == "__main__":
    if "--sse" in sys.argv:
        port = 8100
        for i, arg in enumerate(sys.argv):
            if arg == "--port" and i + 1 < len(sys.argv):
                port = int(sys.argv[i + 1])
        mcp.run(transport="sse", port=port)
    else:
        mcp.run(transport="stdio")
