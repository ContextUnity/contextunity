"""Tests for SQL tool validation and execution guards."""

from __future__ import annotations

import threading

import pytest
from contextunity.core.types import JsonDict

from contextunity.router.modules.tools.sql import SQLToolConfig, execute_sql, validate_sql

pytestmark = pytest.mark.unit


class TestValidateSqlComments:
    @pytest.mark.ordinary
    def test_mysql_hash_comment_stripped(self) -> None:
        result = validate_sql(
            "SELECT 1 #; DROP TABLE users",
            config=SQLToolConfig(dialect="mysql"),
        )
        assert result.get("valid") is True
        sql = str(result.get("sql", ""))
        assert "DROP" not in sql.upper()

    @pytest.mark.ordinary
    def test_postgresql_does_not_strip_hash(self) -> None:
        result = validate_sql(
            "SELECT '#not-a-comment' AS x",
            config=SQLToolConfig(dialect="postgresql"),
        )
        assert result.get("valid") is True


class TestExecuteSqlTimeout:
    @pytest.mark.slow
    def test_statement_timeout_ms_enforced(self) -> None:
        executor_release_signal = threading.Event()
        executor_started = threading.Event()
        executor_finished = threading.Event()

        def _blocked_executor(_sql: str) -> JsonDict:
            executor_started.set()
            try:
                # This is a test-controlled completion signal, not a
                # cancellation request. The client deadline must return
                # before this worker is allowed to finish.
                # Bounded so an unenforced deadline fails below instead of hanging.
                _ = executor_release_signal.wait(timeout=30)
            finally:
                executor_finished.set()
            return {"columns": [], "rows": [], "row_count": 0}

        cfg = SQLToolConfig(
            db_executor=_blocked_executor,
            statement_timeout_ms=50,
        )
        try:
            result = execute_sql("SELECT 1", config=cfg)

            assert result.get("success") is False
            assert "timed out" in str(result.get("error", "")).lower()
            assert "after 50ms" in str(result.get("error", ""))
            assert executor_started.wait(timeout=30)
            # The caller returns on the configured deadline, not after the
            # executor's test-controlled cleanup.
            assert not executor_finished.is_set()
        finally:
            # _call_db_executor cannot interrupt a running Python thread.
            # Allow the test worker to finish, then join it in cleanup.
            executor_release_signal.set()
            assert executor_finished.wait(timeout=30)
