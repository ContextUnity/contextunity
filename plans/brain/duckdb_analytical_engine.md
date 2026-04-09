# 🦆 DuckDB Analytical Engine (In-Memory OLAP) Plan

## 📌 Overview
Currently, ContextUnity's architecture relies on **PostgreSQL (via ContextBrain)** as the primary and single store for both short-term memory (sessions, chat) and long-term memory (vectors via `pgvector`, execution traces).
However, Postgres (an OLTP database) struggles with heavy analytical queries or dealing with gigabytes of unstructured / "flat" data (CSV, Parquet).

This plan outlines the strategy to fully adopt **DuckDB** as a supplementary **in-memory OLAP (analytical) engine** for our workloads. DuckDB is already partially implemented in ContextBrain (as `DuckDBStore` and `Journal`) but is not yet fully integrated into the business logic of other services and agents.

---

## 🚀 Potential Use Cases

### 1. 💉 Medical & Secure Data Analysis (ContextRouter / CONTEXTMED Agents)
For the analytical agent in the CONTEXTMED project, it is unacceptable to leak gigabytes of confidential patient reports into the shared PostgreSQL for LLM semantic search.
**DuckDB Solution**:
- Data lies at rest as secure Parquet files (e.g., `/data/secure_reports.parquet`).
- The analytical agent (in ContextRouter) is given a specific tool (`SQLDataAnalyzerTool`) backed by an `in-memory DuckDB` connection.
- The agent independently generates SQL queries (`SELECT MKB10, COUNT(*) FROM read_parquet(...) GROUP BY MKB10`), sends them to the tool, and receives only the aggregated, anonymized results.
- The raw data never leaves the isolated Worker space. When the query finishes, the in-memory database is instantly destroyed (zero risk of data leakage).

### 2. 📊 Dashboard Analytics Acceleration (ContextView)
Right now, `ContextView` executes slow aggregate queries against `brain.agent_traces` (average `timing_ms`, token counts, grouped by `agent_id`).
**DuckDB Solution**:
- Implement periodic dumping (e.g., daily) of `agent_traces` logs into `.parquet` backup files.
- `ContextView` can process months or years of history dashboards via `DuckDBStore` and Parquet files thousands of percent faster than "pure" Postgres, freeing the primary DB from heavy full-table scans.

### 3. 🛍️ Catalog and Price List Management (ContextCommerce)
When integrating PIM systems, we often receive gigantic price lists or catalogs from suppliers (CSV/Excel).
**DuckDB Solution**:
- `ContextCommerce` can import and parse a "dirty" `.csv` via DuckDB in a fraction of a second.
- Perform a fast in-memory `JOIN` between our existing transactional products table and the supplier's file to find deltas or new products by SKU.
- Only *changed* rows are then sent to the primary database for updates. This relieves Postgres from massive "dummy" `UPSERT` operations.

### 4. 🧠 Agent Reflection and Memory (Journal)
The current `ContextBrain/journal.py` code contains a `reflections` table running in DuckDB.
**DuckDB Solution**:
- Switch the `Journal` engine from `:memory:` to persisting to a local file (e.g., `brain_journal.duckdb`).
- Allow Router agents to query the journal (`BrainService.GetReflections`) before making critical decisions ("Have I made similar mistakes in the past?").
- Agents can summarize a "reflection report" over 10,000 previous entries in a few milliseconds, as DuckDB computes these aggregations instantly.

---

## 🛠️ Implementation Plan

### Phase 1: Integrate `DuckDB` into ContextRouter Tools
- [ ] Write a `DuckDBAnalyticalTool` inside the `contextrouter/modules/tools/` directory.
- [ ] Bind this tool to specific agents in their `AgentConfig` (especially for the CONTEXTMED project).
- [ ] Train the LLM (update system prompts) to generate valid DuckDB SQL queries against connected `.parquet`/`.csv` datasets.
- [ ] Write tests ensuring destructive queries (DROP, DELETE, INSERT) are blocked, or enforce a strict READ ONLY mode on the connection.

### Phase 2: Validate Commerce & Journal Use Cases
- [ ] Enable file-backed persistence for `ContextBrain`'s `Journal` component (pass a file path to `db_path`).
- [ ] Link the "Reflection" capability on the router side with the gRPC memory read method (via Brain Service).
- [ ] Extensively test parsing huge price lists (using `read_csv_auto()` / `read_parquet()`) in `ContextCommerce`.

### Phase 3: Offload Heavy Aggregations to Background (Worker/Temporal)
- [ ] Write a Temporal workflow (in `ContextWorker`) that runs nightly to export "cold" traces into `.parquet` files via `COPY TO`.
- [ ] Update `brain_db.py` in `ContextView` to mix data sources: pull hot/recent data from PostgreSQL, and query historical statistics efficiently from Parquet files via DuckDB.

---

## 🔒 Security Model
- **Strict Read-Only Mode**: All agent tools executing LLM-generated SQL against DuckDB MUST spawn connections with `read_only=True` or rigidly restrict table mutations. The agent is strictly forbidden from modifying or dropping analytical dumps.
- **Path Confinement (Sandboxing)**: High-speed reading functions (e.g., `read_csv`, `read_parquet`) MUST only have permissions to read files inside a pre-approved `/data/analytics` directory. Potential Remote File Inclusion (LFI) attempts by the LLM (e.g., `SELECT * FROM read_csv('/etc/passwd')`) must be strictly blocked by path interceptors or by restricting DuckDB from accessing unsafe system directories.
