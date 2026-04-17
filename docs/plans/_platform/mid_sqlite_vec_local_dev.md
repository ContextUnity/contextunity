# Local Vector Storage with SQLite-Vec & Postgres Export

A feature implementation plan to add local development vector storage using `sqlite-vec` (replacing the need to always run PostgreSQL + pgvector locally) and a CLI utility to seamlessly export local knowledge bases to a production PostgreSQL database.

## Objective
1. Make the ContextUnity local developer experience frictionless by enabling vector search natively through SQLite.
2. Abstract the Brain service's vector logic so it can transparently switch between `pgvector` (production) and `sqlite-vec` (local dev).
3. Provide a robust CLI tool (`python -m contextunity.brain.cli export-vectors`) to migrate successfully embedded knowledge graphs and vectors from a local developer's machine to the staging/production PostgreSQL cluster.

---

## Architectural Context
Currently, `ContextBrain` requires PostgreSQL with the `pgvector` extension. To improve the local developer experience, we need to allow falling back to `sqlite-vec` when a development connection string (`sqlite:///`) is provided. This task abstracts `PostgresVectorStore` into a base interface and implements `SqliteVecStore`. 

The `sqlite-vec` library provides a C-extension for SQLite that is highly compatible with the cosine-distance querying we do in Postgres.

---

## Proposed Changes

### Phase 1: Vector Store Abstraction
Currently, the ContextBrain assumes a PostgreSQL connection string.
1. **[MODIFY] `services/brain/src/contextunity/brain/config.py`**:
   - Update database validation to allow `sqlite:///` connection strings without throwing setup errors.
   - Introduce `VECTOR_BACKEND` config flag (auto-detected from the DSN).
2. **[NEW] `services/brain/src/contextunity/brain/storage/base.py`**:
   - Extract a `BaseVectorStore` interface defining the generic methods (`add_embeddings`, `similarity_search`).
3. **[NEW] `services/brain/src/contextunity/brain/storage/sqlite_vec.py`**:
   - Implement `SqliteVecStore` utilizing the `sqlite-vec` Python library. It must support the exact same hybrid search/distance metric contracts as `pgvector`.
4. **[MODIFY] `services/brain/pyproject.toml`**:
   - Add `sqlite-vec` as a core dependency for the brain service.

### Phase 2: Typer CLI Enhancements (`contextunity.brain.cli`)
1. **[MODIFY] `services/brain/src/contextunity/brain/cli/server.py` (start command)**:
   - Handle the case where `POSTGRES_URL` is omitted and automatically spin up the `sqlite-vec` engine into `brain.sqlite3`.
   - On startup, log clearly: `[Brain] Running in Local Development mode (SQLite-Vec)`.

### Phase 3: Export Utility (`python -m contextunity.brain.cli export-vectors`)
1. **[NEW] `services/brain/src/contextunity/brain/cli/export.py`**:
   - Create a new CLI command: `python -m contextunity.brain.cli export-vectors`.
   - **Arguments**: 
     - `--target` (DSN to the production Postgres database, required).
     - `--tenant-id` (Optional, to export a specific tenant's knowledge).
2. **Execution Flow**:
   - **Extract**: Connect to the local `sqlite.db` using `sqlite-vec` and fetch all embeddings, metadata payloads, and taxonomy mappings.
   - **Transform**: Map the SQLite schema into the SQLAlchemy/pgvector models expected by production.
   - **Load (Batch)**: Use chunked inserts (`bulk_save_objects` or `execute_values`) into the target Postgres database.

---

## Verification Plan

### Automated Tests
1. **Distance Metric Alignment**: 
   - A unit test matching `SqliteVecStore` output against `PostgresVectorStore` on an identical dummy dataset. The top-K returned results must match, with the cosine distance score identical up to floating-point tolerance.
2. **Export Logic**:
   - A unit test for the `export-vectors` command logic mapping data properly to a mocked SQLAlchemy postgres session.

### Manual Verification
1. Run `python -m contextunity.brain` with an empty `.env` and verify the RAG pipeline stores vectors locally in `brain.sqlite3`.
2. Run `python -m contextunity.brain.cli export-vectors --target postgresql://...` and verify the remote database correctly inserts the embeddings without duplication errors.
