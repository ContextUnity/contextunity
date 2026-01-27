# ContextCommerce

ContextCommerce is the e-commerce processing hub of the ContextUnity ecosystem. It is built on **Django** and handles product harvesting, normalization, and catalogue management.

## Key Features

- **Harvester**: Ingests product feeds from various suppliers.
- **Taxonomy Management**: Defines and synchronizes master taxonomy (Categories, Colors, etc.) to ContextBrain.
- **Oscar E-commerce**: (Optional/Future) Integration with Django Oscar for checkout flow.

## Getting Started

### Prerequisites

- Python 3.13+
- PostgreSQL
- `uv` package manager

### Installation

1.  **Clone & Install**:
    ```bash
    uv sync
    ```
2.  **Environment**: Create `.env` based on `.env.example`.
    ```bash
    DATABASE_URL=postgres://user:pass@host:5432/traverse
    ```
3.  **Migrations**:
    ```bash
    uv run manage.py migrate
    ```

### Running

Start the Django development server:
```bash
uv run manage.py runserver
```

### Database Access

To access the Django database shell (using credentials from `.env`):
```bash
mise run db_shell
```

## Taxonomy Synchronization

ContextCommerce manages the master taxonomy definitions in YAML files.

Run the sync command to push these definitions to the Brain service:

```bash
mise run taxonomy_sync
```

## Project Structure

- `src/harvester`: Main app for product ingestion and taxonomy management.
- `src/harvester/metadata`: YAML definitions for taxonomy.
- `src/harvester/management/commands`: Custom CLI commands (like `taxonomy_sync`).

## Useful Links

- PIM Dashboard: http://localhost:8000/ag-ui/products/
- Dealers Editor: http://localhost:8000/ag-ui/dealers/
- Django Admin: http://localhost:8000/django-admin/
- DealerProducts Admin: http://localhost:8000/django-admin/harvester/dealerproduct/
- Import History: http://localhost:8000/django-admin/harvester/importraw/
- Oscar Dashboard: http://localhost:8000/dashboard/
- Wagtail CMS: http://localhost:8000/admin/
