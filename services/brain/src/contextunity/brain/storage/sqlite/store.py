"""Composed SQLite-Vec storage backend for local Brain.
Assembles domain mixins into a single class implementing
``BrainStorageProtocol``.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from contextunity.core import get_contextunit_logger
from contextunity.core.config import prepare_default_state_db

from contextunity.brain.embedding_space import DEFAULT_EMBEDDING_DIMENSION
from contextunity.brain.storage._braincell_hash_rows import validate_persisted_braincell_hash_rows
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL

from ._schema_catalog_validation import (
    sqlite_v1_catalog_is_canonical,
    sqlite_v1_pre_retirement_catalog_is_canonical,
    sqlite_v1_pre_trace_catalog_is_canonical,
)
from ._schema_engrams import engram_source_grant_statements
from ._schema_source_lifecycle import validate_existing_v1_source_lifecycle_cells
from ._schema_upgrade import (
    drop_retired_consolidation_catalog,
    upgrade_canonical_source_catalog,
    upgrade_execution_trace_v1_catalog,
)
from .blackboard import BlackboardMixin
from .cell_edges import CellEdgesMixin
from .cells import CellsMixin
from .connection import SqliteConnectionMixin
from .conversation_history import ConversationHistoryMixin
from .embedding_jobs import EmbeddingJobsMixin
from .engram_operation_receipts import SqliteEngramOperationReceiptsMixin
from .engram_proposals import EngramProposalsMixin
from .engram_resolution import EngramResolutionMixin
from .engram_source_grants import SqliteEngramSourceGrantsMixin
from .engram_transitions import EngramTransitionsMixin
from .engram_views import EngramViewsMixin
from .graph_enrichment import DocumentGraphStorageMixin
from .outcomes import OutcomeObservationsMixin
from .schema import (
    SCHEMA_VERSION,
    build_core_ddl,
    build_vector_ddl,
    ensure_cell_edge_traversal_indexes,
    ensure_cell_source_lifecycle_cells,
    reject_legacy_documentation_for_clean_start,
)
from .search import SearchMixin
from .source_lifecycle import SourceLifecycleMixin
from .synapses import SynapsesMixin
from .trace_artifacts import TraceArtifactsMixin
from .traces import TracesMixin
from .udb import UdbMixin

logger = get_contextunit_logger(__name__)


class SqliteBrainStore(
    SqliteEngramSourceGrantsMixin,
    SqliteEngramOperationReceiptsMixin,
    EngramResolutionMixin,
    EngramViewsMixin,
    EngramTransitionsMixin,
    EngramProposalsMixin,
    DocumentGraphStorageMixin,
    CellEdgesMixin,
    SourceLifecycleMixin,
    CellsMixin,
    ConversationHistoryMixin,
    TraceArtifactsMixin,
    TracesMixin,
    UdbMixin,
    SearchMixin,
    BlackboardMixin,
    SynapsesMixin,
    OutcomeObservationsMixin,
    EmbeddingJobsMixin,
    SqliteConnectionMixin,
):
    """Local SQLite backend for Brain Service.

    Mirrors ``PostgresBrainStore`` mixin composition.
    Uses sqlite-vec for vector similarity when available.
    """

    db_path: Path
    vector_dim: int

    def __init__(
        self,
        db_path: str | None = None,
        vector_dim: int = DEFAULT_EMBEDDING_DIMENSION,
    ):
        """Create the local SQLite database and initialize its schema.

        Args:
            db_path: Explicit database path; ``~`` is expanded and parent
                directories are created. ``None`` selects
                ``<config dir>/db/brain.sqlite3`` in an owner-only directory.
            vector_dim: Embedding dimension used by local vector tables.
        """
        if db_path is None:
            self.db_path = prepare_default_state_db("brain.sqlite3")
        else:
            self.db_path = Path(db_path).expanduser()
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.vector_dim = vector_dim
        self._init_schema()

    def _init_schema(self) -> None:
        """Create tables if they don't exist."""
        if not self.has_sqlite_vec():
            logger.warning(
                (
                    "sqlite-vec not installed — vector search disabled. "
                    "Install with: pip install sqlite-vec"
                )
            )

        with self._get_connection() as db:
            _ = db.execute("PRAGMA foreign_keys=OFF")
            _ = db.execute("BEGIN IMMEDIATE")
            tables = {
                str(row[0])
                for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' AND name <> 'sqlite_sequence'"
                )
            }
            if tables:
                upgrade_canonical_source_catalog(db, vector_dim=self.vector_dim)
                for statement in engram_source_grant_statements():
                    _ = db.execute(statement)
                is_pre_trace = sqlite_v1_pre_trace_catalog_is_canonical(
                    db, vector_dim=self.vector_dim
                )
                is_pre_retirement = sqlite_v1_pre_retirement_catalog_is_canonical(
                    db, vector_dim=self.vector_dim
                )
                if is_pre_trace or is_pre_retirement:
                    baseline = db.execute(
                        "SELECT value FROM schema_meta WHERE key = ?",
                        ("brain_schema_baseline",),
                    ).fetchone()
                    if baseline is None or baseline[0] != "v1":
                        raise sqlite3.IntegrityError("SQLite Brain schema requires the v1 baseline")
                upgrade_execution_trace_v1_catalog(db, vector_dim=self.vector_dim)
                drop_retired_consolidation_catalog(
                    db,
                    recognized_legacy_catalog=is_pre_trace or is_pre_retirement,
                )
                if not sqlite_v1_catalog_is_canonical(db, vector_dim=self.vector_dim):
                    db.execute("SAVEPOINT cell_edge_traversal_indexes")
                    ensure_cell_edge_traversal_indexes(db)
                    if sqlite_v1_catalog_is_canonical(db, vector_dim=self.vector_dim):
                        db.execute("RELEASE SAVEPOINT cell_edge_traversal_indexes")
                    else:
                        db.execute("ROLLBACK TO SAVEPOINT cell_edge_traversal_indexes")
                        db.execute("RELEASE SAVEPOINT cell_edge_traversal_indexes")
                        raise sqlite3.IntegrityError(
                            "SQLite Brain schema violates the complete v1 catalog"
                        )
                reject_legacy_documentation_for_clean_start(db)
                validate_existing_v1_source_lifecycle_cells(db, vector_dim=self.vector_dim)
                baseline = (
                    db.execute(
                        "SELECT value FROM schema_meta WHERE key = ?",
                        ("brain_schema_baseline",),
                    ).fetchone()
                    if "schema_meta" in tables
                    else None
                )
                if baseline is None or baseline[0] != "v1":
                    raise sqlite3.IntegrityError("SQLite Brain schema requires the v1 baseline")
                rows = db.execute(
                    "SELECT tenant_id, user_id, cell_kind, source_type, content, struct_data, "
                    "content_hash FROM cells"
                ).fetchall()
                validate_persisted_braincell_hash_rows(rows)
                db.commit()
                _ = db.execute("PRAGMA foreign_keys=ON")
                _ = db.execute("PRAGMA journal_mode=WAL").fetchone()
                return

            for stmt in build_core_ddl():
                _ = db.execute(stmt)
            ensure_cell_source_lifecycle_cells(db)

            if self.has_sqlite_vec():
                for stmt in build_vector_ddl(self.vector_dim):
                    try:
                        _ = db.execute(stmt)
                    except sqlite3.OperationalError as e:
                        logger.debug("Vector table init: %s", e)
                if (
                    db.execute(
                        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'vec_cells'"
                    ).fetchone()
                    is not None
                ):
                    _ = db.execute(
                        f"""
                        DELETE FROM vec_cells
                        WHERE node_id IN (
                            SELECT cells.id FROM cells WHERE NOT {CELL_CURRENTNESS_SQL}
                        )
                        """
                    )

            # Track schema version
            _ = db.execute(
                "INSERT OR REPLACE INTO schema_meta (key, value) VALUES (?, ?)",
                ("schema_version", str(SCHEMA_VERSION)),
            )
            _ = db.execute(
                "INSERT OR REPLACE INTO schema_meta (key, value) VALUES (?, ?)",
                ("canonical_document_clean_start", "v1"),
            )
            _ = db.execute(
                "INSERT OR REPLACE INTO schema_meta (key, value) VALUES (?, ?)",
                ("brain_schema_baseline", "v1"),
            )
            db.commit()
            _ = db.execute("PRAGMA foreign_keys=ON")
            _ = db.execute("PRAGMA journal_mode=WAL").fetchone()

        logger.info(
            "SQLite backend ready: %s (schema_v%d, vec=%s)",
            self.db_path,
            SCHEMA_VERSION,
            self.has_sqlite_vec(),
        )

    async def ensure_schema(
        self,
        *,
        vector_dim: int = DEFAULT_EMBEDDING_DIMENSION,
    ) -> None:
        """Schema is ensured on ``__init__``."""
        _ = vector_dim
        logger.info("SQLite schema already initialized at %s", self.db_path)

    async def close(self) -> None:
        """No-op — SQLite connections are per-call."""
        pass


__all__ = ["SqliteBrainStore"]
