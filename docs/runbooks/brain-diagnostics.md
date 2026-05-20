# ContextBrain Diagnostics & Operations Runbook

This guide covers operational commands, setup steps, and diagnostic SQL queries for managing the ContextBrain service.

## Service Management

### Running the Service Locally
```bash
cd services/brain
uv run contextbrain serve
```

### Running Unit & Integration Tests
```bash
cd services/brain
uv run --package contextunity-brain pytest
```

### Running Database Migrations (Alembic)
```bash
cd services/brain
uv run alembic upgrade head
```

---

## Diagnostic SQL Queries

Connect to the ContextBrain PostgreSQL database (`BRAIN_DATABASE_URL`) to inspect system states:

### 1. Check Knowledge Store Size and Distribution
```sql
-- Total number of nodes in the vector/knowledge store
SELECT count(*) FROM knowledge_nodes;

-- Group by data source type (e.g. documentation, web crawl, manual upload)
SELECT source_type, count(*) FROM knowledge_nodes GROUP BY source_type;
```

### 2. Inspect Graph Connections & Relationships
```sql
-- Count relationships grouped by connection type
SELECT relation_type, count(*) FROM knowledge_edges GROUP BY relation_type;
```

### 3. Check pgvector Index Health and Status
```sql
-- Verify that pgvector indexes are active and queryable
SELECT * FROM pg_stat_user_indexes WHERE relname LIKE '%embedding%';
```

### 4. Inspect Hierarchical Category Taxonomy Nodes
```sql
-- Group taxonomy classes by domain (e.g. category, color, material)
SELECT domain, count(*) FROM taxonomy_nodes GROUP BY domain;
```

### 5. Monitor Ingested News Engine Status
```sql
-- Total number of news feed items
SELECT count(*) FROM news_posts;

-- Group posts by publishing or editorial status
SELECT status, count(*) FROM news_posts GROUP BY status;
```
