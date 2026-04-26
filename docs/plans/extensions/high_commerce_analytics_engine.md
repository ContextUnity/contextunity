# Commerce Archival & Backup Infrastructure
**Initiative**: Commerce / Operations
**Priority**: High
**Status**: 🚧 In Progress

## 1. Context & Goal

Commerce PIM collects continuous stock and price changes from 15+ suppliers. History tables store **change-only deltas** (compact), but will grow indefinitely. We need:

1. **Parquet archival** — move old history to S3 (R2) as compressed Parquet, keep hot window in PostgreSQL
2. **Backup strategy** — automated `pg_dump` → S3 with retention + recovery CLI
3. **Data migration** — old `harvester_db` reference data → Traverse Django DB

**Rationale**: Operational necessity. Without archival, history tables grow unbounded. Without backups, data loss is one disk failure away.

### Current data state (verified 2026-04-25)
```
OLD DB (192.168.77.161:5432 / harvester_db) — 4 schemas, ~2.7 GB:
  harvester schema (main data):
    product:               56,055 rows (96 MB)
    dealer_stock_hist:    250,184 rows (536 MB)  ← from 2025-11-28
    dealer_stock_current:  56,002 rows (50 MB)
    product_price_hist:   470,183 rows (94 MB)   ← from 2025-11-28
    product_price_current:167,045 rows (176 MB)
    import_payload:         2,354 rows (1,465 MB) ← raw file payloads
    import_raw:               126 rows
    brand:                    855 rows
    dealer:                    15 rows
    dealer_price_column:       89 rows
    supplier_credential:        1 row

  site_traverse schema (Horoshop sync):
    product:         9,249 rows (172 MB)
    offer_raw:      18,498 rows (63 MB)

  canonical schema (KG + matching):
    canonical_item:  92,724 rows (38 MB)
    kg_node:         64,507 rows (53 MB)
    kg_edge:         57,005 rows (22 MB)
    product_mapping: 55,868 rows (32 MB)

  public schema (legacy duplicates, small)

  Date range: 2025-11-28 → 2026-04-24 (5 months)
  Existing backups: ~540 MB/day compressed (.sql.gz)

TRAVERSE DB (192.168.77.161:5432 / traverse):
  harvester_dealer_product:           46,617 rows (76 MB)
  harvester_dealer:                       15 rows
  harvester_brand:                       286 rows
  All history tables:                      0 rows ← pipeline not yet run via Django
```

**Key finding**: Both databases are on the **same server** (`192.168.77.161`). All stock/price history is in the old `harvester_db` (in the `harvester` schema, not `public`). The Django Traverse DB has products but no history data yet.

## 2. Boundaries & Invariants

### History tables = change deltas only
```python
if old_qty is None or abs(old_qty - new_qty) > 0.0001:
    changed_items.append(item)  # Only write to hist on actual change
```
Growth is proportional to actual changes, not fetch frequency.

### FX rates = per-supplier
FX rate comes from the **supplier's price list**, not a centralized source (NBU). When a transformer processes multi-currency prices, the rate is embedded in the price record's `raw_payload`:
```json
{"amount": 1500.00, "currency": "EUR", "fx_rate": 41.5, "fx_source": "supplier_pricelist"}
```
No separate `fx_rate` table needed. The old `fx_rate` table has 0 rows — unused.

### Credential storage ✅ Done
- `Dealer.credential_value` → JSONField + Fernet encryption
- Migration `0018_dealer_credential_jsonfield.py`

## 3. Execution Steps (Embedded ToDo)

### Phase 1: Parquet Archive Infrastructure
- [ ] **1.1 Add DuckDB + PyArrow dependencies** to Traverse project (`pyproject.toml`)
- [ ] **1.2 Create `manage.py archive_history` command**
  - Export `stock_hist` / `price_hist` records older than N days to Parquet
  - Partition: `s3://traverse-archive/stock_hist/year=YYYY/month=MM/dealer=CODE.parquet`
  - Upload to S3 (R2)
  - Delete archived rows from PostgreSQL
  - Verify row counts before/after
- [ ] **1.3 Create `manage.py analytics query` command**
  - Unified query: reads from PostgreSQL (hot) + S3/Parquet (archive) transparently
  - DuckDB for Parquet reads, Django ORM for hot data
  - CLI: `manage.py analytics query --dealer shambala --metric stock --from 2025-01 --to 2025-06`
- [ ] **1.4 Configure S3 (R2) bucket** — `traverse-archive` bucket + credentials

### Phase 2: Backup Strategy
- [ ] **2.1 Create `manage.py db_backup` command**
  - `pg_dump --format=custom` → local + S3
  - Includes both `traverse` and `harvester_db` databases
  - Timestamped: `traverse_2026-04-25_0300.dump`
- [ ] **2.2 Create `manage.py db_restore` command**
  - Restore from local path or S3 URL
  - Selective table support (`--tables harvester_dealer_product`)
  - Pre-restore verification (confirm target DB, show row counts)
- [ ] **2.3 Retention policy**
  - Local: 7 daily
  - S3: 30 daily + 12 monthly
  - Auto-cleanup via management command or cron
- [ ] **2.4 Post-backup verification**
  - Row count sanity check after backup completes
  - Optional: checksum comparison
  - Log results + optional notification

### Phase 3: Old DB Reference Data Migration
- [ ] **3.1 Migrate `price_type` (10 rows)** → `harvester_price_type`
- [ ] **3.2 Migrate `dealer` references** — verify 15 dealers match between old and new
- [ ] **3.3 Migrate `import_raw` (7 rows) + `import_payload` (2 rows)** → archive to Parquet (too few to matter, but preserve for completeness)
- [ ] **3.4 Verify old `harvester_db` can be decommissioned** — ensure all useful data is in Traverse Django DB

## 4. User Review Required

> [!IMPORTANT]
> **S3 bucket**: Do you already have an R2/S3 bucket for Traverse archives? If not, what naming convention and region?

> [!IMPORTANT]
> **Retention policy**: 7 daily local + 30 daily S3 + 12 monthly S3 — does this match your expectations?

> [!IMPORTANT]
> **Archive window**: How many days of hot data to keep in PostgreSQL? Proposed: 90 days. After that → Parquet on S3.
