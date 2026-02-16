# PostgreSQL Production Hardening & Disaster Recovery

> **Status:** PLANNED
> **Priority:** HIGH (before production traffic)
> **Target:** `cu-data` container (8 vCPU, 8GB RAM)

## 1. Performance Tuning (8GB RAM Profile)

Optimize `postgresql.conf` for the specific workload (heavy reads, vector search, moderate writes).

### Memory Settings
- **`shared_buffers`**: `2GB` (25% of RAM). Dedicated memory for caching data blocks.
- **`effective_cache_size`**: `6GB` (75% of RAM). Hint to query planner about OS file cache availability.
- **`work_mem`**: `64MB`. Memory per operation (sort/hash). Higher prevents disk spilling for complex vector queries.
- **`maintenance_work_mem`**: `512MB`. Speeds up index creation (critical for `hnsw` build) and vacuuming.

### Checkpoint & WAL
- **`wal_level`**: `replica` (Required for PITR/Archiving).
- **`max_wal_size`**: `4GB`. Larger WAL prevents frequent checkpoints during bulk ingestion (Harvester).
- **`min_wal_size`**: `1GB`.
- **`checkpoint_timeout`**: `15min`. Reduce I/O spikes by spreading out disk writes.

### Parallel Queries
- **`max_parallel_workers_per_gather`**: `4`. Leverage 8 vCPU for faster vector scans.
- **`max_worker_processes`**: `8`.

## 2. Disaster Recovery: WAL Archiving (PITR)

Implement **Point-in-Time Recovery** to restore the database to *any second* in the past. This protects against accidental deletions (human error) or corruption.

### Tool Selection: `pgbackrest`
Industry standard. Efficient, reliable, supports S3/MinIO/Local.

### Architecture
```mermaid
graph LR
    PG[Postgres Primary] -->|Stream WAL continuously| Repo[Backup Repository]
    Repo -->|Daily Full Backup| S3[Cloud/NAS Storage]
    
    subgraph "Recovery"
        S3 -->|Restore Backup| NewPG[New Instance]
        Repo -->|Replay WALs| NewPG
    end
```

### Implementation Steps
1.  **Install `pgbackrest`** on `cu-data`.
2.  **Configure S3/MinIO Bucket** (e.g., Cloudflare R2 - cheaper, AWS S3 compatible).
3.  **Configure `pgbackrest.conf`**:
    ```ini
    [global]
    repo1-type=s3
    repo1-path=/pgbackrest
    repo1-s3-endpoint=...
    repo1-s3-bucket=contextunity-backups
    repo1-s3-key=...
    repo1-s3-region=auto
    repo1-retention-full=14 # Keep 2 weeks of full backups
    
    [contextunity_stanza]
    pg1-path=/var/lib/postgresql/16/main
    ```
4.  **Enable Archiving in Postgres**:
    ```ini
    archive_mode = on
    archive_command = 'pgbackrest --stanza=contextunity_stanza archive-push %p'
    ```
5.  **Schedule Backups (Cron)**:
    - **Full Backup:** Weekly (Sunday 03:00)
    - **Differential Backup:** Daily (03:00)
    - **Internal Backup:** Every 6 hours (?)

## 3. Logical Backups (`pg_dump`)

Defense-in-depth. WAL is binary and version-specific. Logical dumps are SQL scripts — portable across major versions and architectures.

### Strategy
1.  **Daily Cron Job:** Run `pg_dumpall --clean --if-exists | gzip > /backups/dump_$(date).sql.gz`.
2.  **Rotation:** Keep last 7 days locally.
3.  **Offsite:** Upload to a *different* S3 bucket than pgbackrest (isolate failure domains).

## 4. Monitoring & Alerting

Know before it fails.

### Metrics (via `postgres_exporter`)
- **WAL production rate:** Alert on sudden spikes (bulk delete loop?).
- **Replication Lag:** (If we add replica later).
- **Disk Usage:** Critical alert at 80%.
- **Connection Count:** Alert if approaching `max_connections`.
- **Deadlocks:** Alert on > 0 per minute.

### Health Checks
- `pg_isready` check every 10s.
- **Backup Freshness Check:** Alert if last successful `pgbackrest` backup > 25 hours ago.

## 5. Execution Plan

1.  **Phase 1 (Day 1):** Apply `postgresql.conf` tuning via Ansible.
2.  **Phase 2 (Day 2):** Set up `pg_dump` cron job + generic S3 upload script.
3.  **Phase 3 (Week 2):** Deploy `pgbackrest` and configure WAL archiving to R2. Verify RESTORE procedure (drills).
