# ContextUnity Local Execution Mode (DuckDB + Huey)

This document outlines the architectural changes required to support a zero-dependency, lightweight local development mode (`contextunity up --local`) for the ContextUnity ecosystem, bypassing heavy infrastructure overhead (Temporal, PostgreSQL, Redis).

## 1. Goal

Provide a frictionless, offline-capable developer experience identical to the production environment in behavior, powered by embedded Python engines: **DuckDB** for Brain (vectors + metadata) and **Huey** for Worker (queues + scheduling).

## 2. ContextBrain: Local Vector Storage (DuckDB)

In local mode, the system replaces PostgreSQL + pgvector + Redis with a single file-backed database: `.contextunity/brain_local.duckdb`.

### Zero-config Bootstrap
When Brain starts with `CU_BRAIN_MODE=local`:
1. Connects to `brain_local.duckdb`.
2. Automatically installs and loads the `vss` vector extension (`INSTALL vss; LOAD vss;`) which downloads OS-specific precompiled binaries.
3. Automatically executes DDL logic using `IF NOT EXISTS` to create tables such as `episodic_memory` and `knowledge_items`, mapping `FLOAT[384]` for MiniLM embeddings.
4. Uses `asyncio.to_thread` for all operations to ensure the synchronous DuckDB python driver does not block the asynchronous gRPC framework.

## 3. ContextWorker: Zero-config Planner (Huey)

Temporal is substituted with **Huey**, a lightweight task queue solution. 

### Local Worker Storage (SqliteHuey)
By defaulting to `huey.SqliteHuey(filename='.contextunity/worker_local.db')`, we entirely skip the Redis requirement. This saves runtime state for background jobs into an isolated, discardable SQLite file alongside the Brain database.

## 4. ContextRouter: Seamless Compatibility

The LangGraph-powered Router runs entirely in-memory and dynamically connects to the Local Worker and Local Brain over gRPC. No internal refactoring is required for Router other than environment propagation.

## 5. Orchestration (`contextunity up --local`)

The unified CLI `up` command injects the environment configuration to trigger these fallback engines:
```python
os.environ["WORKER_ENGINE"] = "huey"
os.environ["CU_BRAIN_MODE"] = "local"
os.environ["EMBEDDER_TYPE"] = "local" # Sentinel for SentenceTransformers invocation 
```
