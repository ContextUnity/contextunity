# ContextCommerce MCP Server

Product catalog operations exposed via [Model Context Protocol](https://modelcontextprotocol.io/) (MCP)
for AI assistants (Antigravity, Cursor, Claude Desktop).

## Quick Start

```bash
# stdio (for AI clients)
mise run mcp

# SSE (for web clients / debugging)
mise run mcp:sse

# Direct command
uv run python -m src.mcp.server
uv run python -m src.mcp.server --sse --port 8100
```

## Architecture

```
src/mcp/
├── __init__.py
├── __main__.py
├── django_setup.py          # Django ORM bootstrap (standalone)
├── server.py                # FastMCP entry point (17 tools)
└── tools/
    ├── products.py          # 5 tools — Oscar catalogue products
    ├── suppliers.py         # 4 tools — DealerProduct (supplier inventory)
    ├── matching.py          # 4 tools — Product linking/matching
    └── enrichment.py        # 4 tools — LLM enrichment & taxonomy
```

## Tools Reference

### Products (`tag: products`)

| Tool | Type | Description |
|------|------|-------------|
| `search_products` | query | Search Oscar products by title, brand, category, structure, stock |
| `get_product` | query | Full product detail (variants, stock, images, attributes, linked suppliers) |
| `update_product` | mutate | Edit title, description, UPC, visibility |
| `update_product_price` | mutate | Update price, sale_price, stock quantity |
| `get_catalog_stats` | query | Catalog-wide statistics dashboard |

### Suppliers (`tag: suppliers`)

| Tool | Type | Description |
|------|------|-------------|
| `search_dealer_products` | query | Multi-filter search (name, dealer, SKU, EAN, status) |
| `get_dealer_product` | query | Full detail with enrichment, params, images |
| `list_dealers` | query | All suppliers with product counts and match rates |
| `list_unmatched_products` | query | Products not yet linked to Oscar |

### Matching (`tag: matching`)

| Tool | Type | Description |
|------|------|-------------|
| `find_match_candidates` | query | Multi-strategy candidate finder (SKU → EAN → name → brand+type) |
| `link_products` | mutate | Link supplier → Oscar with price/stock sync |
| `unlink_product` | mutate | Remove a product link |
| `bulk_link_products` | mutate | Link multiple products at once (with progress) |

### Enrichment (`tag: enrichment`)

| Tool | Type | Description |
|------|------|-------------|
| `get_enrichment_status` | query | Check enrichment tasks and results |
| `list_enrichment_queue` | query | Products pending enrichment |
| `enrich_product_description` | mutate | Generate description via LLM (ContextRouter) |
| `get_taxonomy_tree` | query | Browse category hierarchy |

## Client Configuration

### Antigravity

Config file: `~/.gemini/antigravity/mcp_config.json`

```json
{
    "mcpServers": {
        "contextcommerce": {
            "command": "uv",
            "args": ["run", "python", "-m", "src.mcp.server"],
            "cwd": "/home/oleksii/Projects/cu/contextcommerce"
        }
    }
}
```

### Cursor / Claude Desktop

Add to your MCP client settings:

```json
{
    "mcpServers": {
        "contextcommerce": {
            "command": "uv",
            "args": ["run", "python", "-m", "src.mcp.server"],
            "cwd": "/path/to/contextcommerce"
        }
    }
}
```

### SSE (Web / Remote)

```bash
mise run mcp:sse  # starts on port 8100
```

Connect clients to: `http://localhost:8100/mcp`

## Data Model

```
DealerProduct (harvester, ~50k)
  ├── dealer (FK → Dealer, 15+ suppliers)
  ├── brand (FK → Brand)
  ├── canonical_product (FK → Product, nullable)  ← the "link"
  ├── price_retail_uah, price_sale_uah
  ├── quantity, sku, ean
  ├── enrichment (JSON — taxonomy, NER, params)
  └── matching_status (pending/matched/manual/new_product/conflict/skipped)

Oscar Product (catalogue, ~9k)
  ├── structure: standalone | parent | child
  ├── product_class (FK → ProductClass)
  ├── categories (M2M → Category, treebeard)
  ├── StockRecord: price, num_in_stock
  ├── sale_price (native field)
  ├── images (ProductImage)
  ├── attributes (ProductAttributeValue)
  └── translations, extra_attrs (JSON)
```

## Tech Stack

- **FastMCP 2.14.5** — MCP framework (v3 compatible API)
- **Django ORM** — direct DB access via standalone bootstrap
- **Transport**: stdio (default) or SSE
- **Tags**: `products`, `suppliers`, `matching`, `enrichment`, `query`, `mutate`

## Future Improvements

When FastMCP 3.0 reaches stable:
- Upgrade to v3 and use `LocalProvider` for modular tool registration
- Add MCP Resources for static data (brand list, dealer codes, taxonomy)
- Add `--reload` flag for development
- Consider authentication for SSE transport
