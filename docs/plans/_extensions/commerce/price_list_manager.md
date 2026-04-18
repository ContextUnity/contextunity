# Price List Manager (contextunity.commerce PIM)

## 1. Description & Goal
A functional module within contextunity.commerce to manage raw price lists received from suppliers via email (IMAP) or manual upload. It stores the raw file, identifies its type (Preorder, Sale, Restock), and ties it to the Supplier.

### Model `Supplier`
The core (parent) entity for all price lists. This is the source from which we obtain information.
- `name` (CharField): Name of the supplier.
- `code` (SlugField): Readable identifier of the supplier.
- `contact_email` (EmailField): Contact email of the supplier (optional).
- `is_active` (BooleanField): Whether this supplier is currently active.

### Model `PriceListType`
Directory of price list types. This allows flexible expansion of types (e.g., adding new ones via admin).
- `name` (CharField): Name of the type ("Preorder", "Price", "Sale", "Stock", etc.)
- `code` (SlugField): Unique code for system use (e.g., `preorder`, `sale`)
- `is_active` (BooleanField): Whether the type is currently active.

### Model `PriceList`
The main entity to store information about the uploaded price list:
- `title` (CharField): Title of the price list
- `supplier` (ForeignKey to `Supplier` model): Link to the parent supplier (who this price list is from)
- `type` (ForeignKey `PriceListType`): Type of the price list (from the directory above)
- `season_year` (CharField): Season and year (e.g., "SS2026", "Autumn-Winter 2026", or split into 2 fields `season` and `year`)
- `file` (FileField): Uploaded file (supports `.csv`, `.xls`, `.xlsx`, `.xml`)
- `source` (CharField, choices): Upload source (`MANUAL`, `IMAP`)
- `status` (CharField, choices): Current processing status (`NEW`, `PROCESSING`, `COMPLETED`, `FAILED`)
- `created_at` / `updated_at` (DateTimeField): Audit

### Model `IMAPRule` (or `IMAPConfig`)
Since the email connection configuration (email, password/token, server) is set globally via environment variables (e.g., Google Workspace integration), this model will store only the *rules* for processing emails:
- `folder` (CharField): Folder to scan (default `INBOX`)
- `search_criteria` (CharField / JSONField): Rules for email search (e.g., "sender: vendor@brand.com", "subject contains: price")
- `supplier` (ForeignKey to `Supplier` model): Which supplier to link the found file to
- `default_type` (ForeignKey `PriceListType`): Which type to set for found files by default
- `is_active` (BooleanField): Enables/disables auto-sync.

---

## 2. UI / Price Upload Page

The page will be divided into a "Header" (with controls and search) and "Content" (table or grid).

### Header (Filters & Search)
- **"Supplier" Dropdown:** Select2 (or similar AJAX select) with rapid supplier selection.
- **Quick text search:** `search input` field for instant search by price list `title`.
- **Type Filter:** Dropdown list from the `PriceListType` model.
- **"Upload Price" Button:** Opens a modal window for manual upload.

### "Upload Manually" Modal or Form
- File upload field (Drag-and-Drop).
- "Price List Title" text field (can auto-generate from filename).
- "Supplier" selection (required).
- "Price List Type" selection (required).
- "Season / Year" field (required).

### Uploaded Prices Table (Data View)
Table columns:
1. **Title and File** (clickable to download the original file)
2. **Supplier**
3. **Type** and **Season/Year**
4. **Source** (Badge: Uploaded Manually or Automatically via Email)
5. **Upload Date**
6. **Actions** (Delete, Start applying price/parsing)

---

## 3. Background Processing (IMAP Auto-Download)

To automatically download prices, background tasks must be implemented (using `Huey` or `Temporal`):

1. **Periodic Task (e.g., hourly):**
   - The workflow iterates over all active `IMAPConfig`s.
   - Connects to the corresponding email via IMAP protocol.
   - Searches for **unread** emails that match `search_criteria`.
2. **Email Processing:**
   - Reads attached files in the email. If the file matches formats (`xls`, `xlsx`, `csv`), the task downloads it to a temporary directory.
3. **Creating `PriceList`:**
   - Creates a record in the `PriceList` database.
   - `source` is set to `IMAP`.
   - `title` is generated from the email subject or attached filename.
   - The file is automatically attached to the model.
4. **Completion:**
   - The email is marked as "Read" (to avoid re-downloading), or assigned a special tag.

---

## 4. Next Steps

1. **Phase 1: Model Creation.** (Adding tables to the database, creating Django admin panels for `Supplier`, `IMAPConfig`, and `PriceListType`).
2. **Phase 2: Interface (Frontend/Backend View).** (Routing, page creation, HTML templates, manual upload form, integration of Select widgets for search).
3. **Phase 3: `imaplib` Integration.** Writing a service that fetches emails and uploads them into newly created `PriceList`s. Connecting to Huey / Celery / Temporal cron schedule.
4. *(For the future) Phase 4: Universal parsers to process products by SKU from this price list.*
