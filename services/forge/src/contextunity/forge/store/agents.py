"""SQLite-backed store for Agent configuration records."""

from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import TracebackType

from contextunity.core.narrowing import as_json_dict, as_str_list
from contextunity.core.types import JsonDict


@dataclass
class AgentRecord:
    """Agent configuration record."""

    agent_id: str
    agent_name: str
    agent_type: str
    status: str = "active"
    permissions: list[str] = field(default_factory=list)
    allowed_tools: list[str] = field(default_factory=list)
    denied_tools: list[str] = field(default_factory=list)
    tenant_id: str | None = None
    config: JsonDict = field(default_factory=dict)
    last_activity: datetime | None = None
    error_count: int = 0
    request_count: int = 0
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AgentStore:
    """SQLite store for Agent records with thread-safe access."""

    def __init__(self, db_path: str | Path) -> None:
        """Initialize the store and create the schema if needed.

        Args:
            db_path: Path to the SQLite database file.
        """
        self.db_path = Path(db_path)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        """Create tables and indices if they don't exist."""
        with self._lock:
            cursor = self._conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS agents (
                    agent_id TEXT PRIMARY KEY,
                    agent_name TEXT NOT NULL,
                    agent_type TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    permissions TEXT NOT NULL DEFAULT '[]',
                    allowed_tools TEXT NOT NULL DEFAULT '[]',
                    denied_tools TEXT NOT NULL DEFAULT '[]',
                    tenant_id TEXT,
                    config TEXT NOT NULL DEFAULT '{}',
                    last_activity TEXT,
                    error_count INTEGER NOT NULL DEFAULT 0,
                    request_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_agents_tenant_id ON agents(tenant_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_agents_status ON agents(status)")
            self._conn.commit()

    def _now_iso(self) -> str:
        """Get current UTC time as ISO-8601 string."""
        return datetime.now(tz=timezone.utc).isoformat()

    def _dumps(self, obj: object) -> str:
        """Serialize to JSON string."""
        return json.dumps(obj, default=str)

    def _loads(self, s: str) -> object:
        """Deserialize from JSON string."""
        return json.loads(s)

    def _row_to_record(self, row: sqlite3.Row) -> AgentRecord:
        """Convert a database row to an AgentRecord."""
        created_at = None
        if row["created_at"]:
            created_at = datetime.fromisoformat(row["created_at"])

        updated_at = None
        if row["updated_at"]:
            updated_at = datetime.fromisoformat(row["updated_at"])

        last_activity = None
        if row["last_activity"]:
            last_activity = datetime.fromisoformat(row["last_activity"])

        return AgentRecord(
            agent_id=row["agent_id"],
            agent_name=row["agent_name"],
            agent_type=row["agent_type"],
            status=row["status"],
            permissions=as_str_list(self._loads(row["permissions"])),
            allowed_tools=as_str_list(self._loads(row["allowed_tools"])),
            denied_tools=as_str_list(self._loads(row["denied_tools"])),
            tenant_id=row["tenant_id"],
            config=as_json_dict(self._loads(row["config"])),
            last_activity=last_activity,
            error_count=row["error_count"],
            request_count=row["request_count"],
            created_at=created_at,
            updated_at=updated_at,
        )

    def upsert(self, record: AgentRecord) -> AgentRecord:
        """Insert or update an agent record.

        Sets created_at on first insert (preserves on update) and always
        sets updated_at to current time.

        Args:
            record: The agent record to insert or update.

        Returns:
            The stored record as fetched from the database.
        """
        with self._lock:
            cursor = self._conn.cursor()
            now_iso = self._now_iso()

            # Check if record exists
            cursor.execute(
                "SELECT created_at FROM agents WHERE agent_id = ?",
                (record.agent_id,),
            )
            existing = cursor.fetchone()
            created_at = existing["created_at"] if existing else now_iso

            cursor.execute(
                """
                INSERT INTO agents (
                    agent_id, agent_name, agent_type, status,
                    permissions, allowed_tools, denied_tools,
                    tenant_id, config, last_activity,
                    error_count, request_count, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(agent_id) DO UPDATE SET
                    agent_name = excluded.agent_name,
                    agent_type = excluded.agent_type,
                    status = excluded.status,
                    permissions = excluded.permissions,
                    allowed_tools = excluded.allowed_tools,
                    denied_tools = excluded.denied_tools,
                    tenant_id = excluded.tenant_id,
                    config = excluded.config,
                    last_activity = excluded.last_activity,
                    error_count = excluded.error_count,
                    request_count = excluded.request_count,
                    updated_at = excluded.updated_at
                """,
                (
                    record.agent_id,
                    record.agent_name,
                    record.agent_type,
                    record.status,
                    self._dumps(record.permissions),
                    self._dumps(record.allowed_tools),
                    self._dumps(record.denied_tools),
                    record.tenant_id,
                    self._dumps(record.config),
                    (record.last_activity.isoformat() if record.last_activity else None),
                    record.error_count,
                    record.request_count,
                    created_at,
                    now_iso,
                ),
            )
            self._conn.commit()

            # Fetch and return the updated record
            cursor.execute(
                "SELECT * FROM agents WHERE agent_id = ?",
                (record.agent_id,),
            )
            row = cursor.fetchone()
            assert row is not None
            return self._row_to_record(row)

    def get(self, agent_id: str, *, tenant_id: str | None = None) -> AgentRecord | None:
        """Retrieve an agent by ID, optionally constrained to one tenant.

        Args:
            agent_id: The agent's unique ID.
            tenant_id: Restrict the lookup to this tenant when provided.

        Returns:
            The agent record, or None if not found or outside the tenant.
        """
        with self._lock:
            cursor = self._conn.cursor()
            query = "SELECT * FROM agents WHERE agent_id = ?"
            params: list[str] = [agent_id]
            if tenant_id is not None:
                query += " AND tenant_id = ?"
                params.append(tenant_id)
            cursor.execute(query, params)
            row = cursor.fetchone()
            if row is None:
                return None
            return self._row_to_record(row)

    def list(
        self,
        *,
        tenant_id: str | None = None,
        status: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> list[AgentRecord]:
        """List agents with optional filtering.

        Args:
            tenant_id: Filter by tenant ID (if None, no filter applied).
            status: Filter by status (if None, no filter applied).
            limit: Maximum number of records to return.
            offset: Number of records to skip.

        Returns:
            List of agent records ordered by tenant_id, agent_name, agent_id.
        """
        with self._lock:
            cursor = self._conn.cursor()
            query = "SELECT * FROM agents WHERE 1=1"
            params: list[str | int] = []

            if tenant_id is not None:
                query += " AND tenant_id = ?"
                params.append(tenant_id)

            if status is not None:
                query += " AND status = ?"
                params.append(status)

            query += " ORDER BY tenant_id, agent_name, agent_id LIMIT ? OFFSET ?"
            params.extend([limit, offset])

            cursor.execute(query, params)
            rows = cursor.fetchall()
            return [self._row_to_record(row) for row in rows]

    def count(
        self,
        *,
        tenant_id: str | None = None,
        status: str | None = None,
    ) -> int:
        """Count agents matching optional filters.

        Args:
            tenant_id: Filter by tenant ID (if None, no filter applied).
            status: Filter by status (if None, no filter applied).

        Returns:
            Number of matching agents.
        """
        with self._lock:
            cursor = self._conn.cursor()
            query = "SELECT COUNT(*) as cnt FROM agents WHERE 1=1"
            params: list[str] = []

            if tenant_id is not None:
                query += " AND tenant_id = ?"
                params.append(tenant_id)

            if status is not None:
                query += " AND status = ?"
                params.append(status)

            cursor.execute(query, params)
            result = cursor.fetchone()
            return result["cnt"] if result else 0

    def delete(self, agent_id: str) -> bool:
        """Delete an agent by ID.

        Args:
            agent_id: The agent's unique ID.

        Returns:
            True if a row was deleted, False otherwise.
        """
        with self._lock:
            cursor = self._conn.cursor()
            cursor.execute("DELETE FROM agents WHERE agent_id = ?", (agent_id,))
            self._conn.commit()
            return cursor.rowcount > 0

    def tenants(self, *, tenant_id: str | None = None) -> list[str]:
        """Get distinct non-null tenant IDs, optionally constrained to one tenant."""
        with self._lock:
            cursor = self._conn.cursor()
            query = "SELECT DISTINCT tenant_id FROM agents WHERE tenant_id IS NOT NULL"
            params: list[str] = []
            if tenant_id is not None:
                query += " AND tenant_id = ?"
                params.append(tenant_id)
            query += " ORDER BY tenant_id"
            cursor.execute(query, params)
            rows = cursor.fetchall()
            return [str(row["tenant_id"]) for row in rows]

    def close(self) -> None:
        """Close the database connection."""
        with self._lock:
            if self._conn:
                self._conn.close()

    def __enter__(self) -> AgentStore:
        """Context manager entry."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Context manager exit."""
        self.close()


def default_store() -> AgentStore:
    """Create a default AgentStore using the forge config data path.

    This factory function reads the database path from the forge configuration.

    Returns:
        An AgentStore instance connected to agents.sqlite3.
    """
    from contextunity.forge.config import get_config

    return AgentStore(get_config().data_path / "agents.sqlite3")


__all__ = ["AgentRecord", "AgentStore", "default_store"]
