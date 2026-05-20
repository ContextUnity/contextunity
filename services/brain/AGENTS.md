# ContextBrain — Agent Instructions

Knowledge layer: vector storage, knowledge graphs, taxonomy hierarchies, and episodic agent memory.

## Entry & Execution
- **Workspace**: `services/brain/`
- **Run**: `uv run python -m contextunity.brain`
- **Tests**: `uv run --package contextunity-brain pytest`
- **Lint**: `uv run ruff check .`

## Strict Boundaries & Tenancy
1. **ContextUnit Only**: All gRPC requests and responses MUST use the `ContextUnit` envelope from `contextunity.core`. No custom payload schemas.
2. **PostgreSQL RLS Tenancy**: All postgres access MUST enforce tenant isolation via Row Level Security (RLS). Every database connection must set the current tenant using:
   ```sql
   SET LOCAL app.current_tenant = '{tenant_id}';
   ```
3. **No Raw SQL in Handlers**: All SQL queries must live in the `storage/` abstraction layer, never inside gRPC handler classes.
4. **Strict Payload Configuration**: Brain payload models use Pydantic `extra="forbid"`. Any client payload MUST provide `tenant_id` for validation.
5. **No Model Orchestration**: Brain does not execute agent loops or make routing calls. It only performs data processing (RAG parsing, embedding generation, graph traversal, and storage).

## Database & Migration Invariants
- **Schema Authority**: `storage/postgres/schema.py` is the single source of truth for DDL.
- **Alembic Migrations**: All schema modifications MUST be accompanied by an Alembic migration script generated under `migrations/`.
- **Embeddings Dimension**: Vector dimension is fixed per deployment via `PGVECTOR_DIM` (e.g., `1536` for OpenAI, `768` for local models). Any mismatch in dimensions between client-side embeddings and the database schema will raise a validation exception.

---

## Workflow Routing Table (Slash Commands)

- **gRPC Brain Client SDK** → [/brain-sdk](file:///.agents/workflows/brain-sdk.md)
