# ContextCommerce: Product Information Management (PIM)

## Overview
ContextCommerce is the **Domain of Business Logic** for retail/inventory. It manages Products, Orders, Suppliers, and Content.

## Architecture
- **Framework**: Django (Oscar-based).
- **Database**: PostgreSQL (Relational Data).
- **Modules**:
    - `catalogue`: Product management.
    - `harvester`: Supplier imports (logic moving to Worker, DB remains here).
    - `partner`: Stock/Price records.

## Integration
- **Worker**: Triggers Harvester tasks.
- **Router**: Uses `CommerceRequest` to query products/stock.
- **Brain**: Consumes Taxonomy updates.

## Key Commands
- `python manage.py harvester_run`: Run import (manual).
- `python manage.py runserver`: Start Admin UI.