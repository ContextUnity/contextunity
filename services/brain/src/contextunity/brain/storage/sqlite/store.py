"""Composed SQLite-Vec storage backend for local Brain.
Assembles domain mixins into a single class implementing
``BrainStorageProtocol``.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from contextunity.core import get_contextunit_logger
from contextunity.core.search_cells import CELL_KINDS, CELL_VISIBILITIES

from contextunity.brain.embedding_space import DEFAULT_EMBEDDING_DIMENSION
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL

from ..user_facts_guard import guard_and_drop_sqlite_user_facts
from ._schema_braincell_hashes import validate_braincell_hashes
from .blackboard import BlackboardMixin
from .cell_edges import CellEdgesMixin
from .cells import CellsMixin
from .connection import SqliteConnectionMixin
from .conversation_history import ConversationHistoryMixin
from .document_graph import DocumentGraphReaderMixin
from .embedding_jobs import EmbeddingJobsMixin
from .graph_enrichment import DocumentGraphStorageMixin
from .outcomes import OutcomeObservationsMixin
from .schema import (
    SCHEMA_VERSION,
    apply_documentation_cell_kind_migration,
    apply_documentation_visibility_migration,
    apply_preflight_renames,
    apply_udb_digest_upgrade,
    build_core_ddl,
    build_vector_ddl,
    ensure_cell_kind_guards,
    ensure_cell_source_lifecycle_cells,
    ensure_cell_visibility_guards,
    ensure_source_type_guards,
    reject_legacy_documentation_for_clean_start,
    validate_graph_enrichment_jobs_schema,
)
from .search import SearchMixin
from .source_lifecycle import SourceLifecycleMixin
from .synapses import SynapsesMixin
from .trace_artifacts import TraceArtifactsMixin
from .traces import TracesMixin
from .udb import UdbMixin

logger = get_contextunit_logger(__name__)


class SqliteBrainStore(
    DocumentGraphReaderMixin,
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
        db_path: str = "~/.contextunity/brain_local.sqlite3",
        vector_dim: int = DEFAULT_EMBEDDING_DIMENSION,
    ):
        """Initialize a new instance of SqliteBrainStore.

        Args:
            db_path (str): The db path parameter.
            vector_dim (int): The vector dim parameter.
        """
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
            # The canonical document lifecycle has a clean-start boundary:
            # inspect legacy documentation state before any bootstrap rename,
            # data rewrite, or lifecycle schema DDL.
            reject_legacy_documentation_for_clean_start(db)
            apply_preflight_renames(db)
            guard_and_drop_sqlite_user_facts(db)

            for stmt in build_core_ddl():
                _ = db.execute(stmt)
            validate_braincell_hashes(db)
            ensure_cell_source_lifecycle_cells(db)
            validate_graph_enrichment_jobs_schema(db)
            version_row = db.execute(
                "SELECT value FROM schema_meta WHERE key = ?", ("schema_version",)
            ).fetchone()
            current_version = int(version_row[0]) if version_row is not None else 0
            if current_version < 13:
                _ = apply_documentation_visibility_migration(db)
            if current_version < 14:
                _ = apply_documentation_cell_kind_migration(db)
            ensure_cell_visibility_guards(db)
            ensure_cell_kind_guards(db)
            allowed = tuple(sorted(CELL_VISIBILITIES))
            placeholders = ", ".join("?" for _ in allowed)
            invalid = db.execute(
                f"SELECT visibility FROM cells WHERE visibility NOT IN ({placeholders}) LIMIT 1",
                allowed,
            ).fetchone()
            if invalid is not None:
                raise ValueError(f"cells contains invalid visibility {invalid['visibility']!r}")
            ensure_source_type_guards(db)
            invalid_source_type = db.execute(
                "SELECT source_type FROM cells WHERE source_type IS NOT NULL "
                "AND (length(source_type) < 1 OR length(source_type) > 128) LIMIT 1"
            ).fetchone()
            if invalid_source_type is not None:
                raise ValueError(
                    f"cells contains invalid source type {invalid_source_type['source_type']!r}"
                )
            allowed_kinds = tuple(sorted(CELL_KINDS))
            kind_placeholders = ", ".join("?" for _ in allowed_kinds)
            invalid_kind = db.execute(
                f"SELECT cell_kind FROM cells WHERE cell_kind NOT IN ({kind_placeholders}) LIMIT 1",
                allowed_kinds,
            ).fetchone()
            if invalid_kind is not None:
                raise ValueError(f"cells contains invalid cell kind {invalid_kind['cell_kind']!r}")
            apply_udb_digest_upgrade(db)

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
            db.commit()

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
        allow_canonical_lifecycle_bootstrap: bool = False,
    ) -> None:
        """Schema is ensured on ``__init__``."""
        _ = vector_dim, allow_canonical_lifecycle_bootstrap
        logger.info("SQLite schema already initialized at %s", self.db_path)

    async def close(self) -> None:
        """No-op — SQLite connections are per-call."""
        pass


__all__ = ["SqliteBrainStore"]
