"""Failed preference commits leave no trace, and chart totals are only measured ones."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.config import SharedSecurityConfig, reset_core_config
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.signing import reset_signing_backend
from contextunity.core.types import JsonDict
from grid_view_spec.types.host import GridPrefs
from starlette.testclient import TestClient
from support.sqlite_admin_client import SqliteAdminStorageClient
from support.trace_fixtures import canonical_terminal_trace, redigest_terminal_trace

from contextunity.forge.app import app
from contextunity.forge.config import ForgeConfig, reset_config, set_config
from contextunity.forge.dashboard.host import SqlitePrefs

_BRAIN_CLIENT = "contextunity.forge.data.brain_admin_client.BrainAdminClient"
_SECRET = "test-platform-secret-for-prefs-and-charts-honesty"
_OLD = GridPrefs(col_presets={"v0": []}, searches=("v0",))
_INSERT_OLD = "INSERT INTO grid_prefs VALUES ('{}', 'grid', '{{\"v0\": []}}', '[\"v0\"]')"
_NEW = GridPrefs(col_presets={"v1": []}, searches=("v1",))


def _save(prefs: SqlitePrefs, subject: str, value: GridPrefs) -> None:
    prefs.save(subject, "grid", col_presets=value.col_presets, searches=value.searches)


def _reopened(db_path: Path, *subjects: str) -> list[GridPrefs]:
    store = SqlitePrefs(db_path)
    try:
        return [store.get(subject, "grid") for subject in subjects]
    finally:
        store.close()


def _wrap_connect[**P](
    connect: Callable[P, sqlite3.Connection],
    monkeypatch: pytest.MonkeyPatch,
    wrap: Callable[[sqlite3.Connection], object] | None = None,
) -> list[sqlite3.Connection]:
    """Give the store ``wrap`` of each real connection it opens; return those connections."""
    opened: list[sqlite3.Connection] = []

    def spy_connect(*args: P.args, **kwargs: P.kwargs) -> object:
        opened.append(connect(*args, **kwargs))
        return wrap(opened[-1]) if wrap else opened[-1]

    spy = SimpleNamespace(connect=spy_connect)
    monkeypatch.setattr("contextunity.forge.dashboard.host.sqlite3", spy)
    return opened


def _write_at_once(db_path: Path, insert: str) -> None:
    """Commit a write from an independent connection that waits for no lock."""
    with closing(sqlite3.connect(db_path, timeout=0, autocommit=True)) as independent:
        for statement in ("BEGIN IMMEDIATE", insert, "COMMIT"):
            independent.execute(statement)


_SHARED_LOCK = ("BEGIN", "SELECT * FROM grid_prefs")
_WRITE_LOCK = ("BEGIN IMMEDIATE",)


@pytest.mark.parametrize(
    ("blocking_sql", "stored"),
    [
        (_SHARED_LOCK, GridPrefs()),
        (_SHARED_LOCK, _OLD),
        (_WRITE_LOCK, GridPrefs()),
        (_WRITE_LOCK, _OLD),
        ((), _OLD),
    ],
    ids=["commit-insert", "commit-overwrite", "execute-insert", "execute-overwrite", "interrupt"],
)
def test_failed_save_rolls_back_and_leaves_store_reusable(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    blocking_sql: tuple[str, ...],
    stored: GridPrefs,
) -> None:
    db_path = tmp_path / "grid_prefs.sqlite"
    opened = _wrap_connect(sqlite3.connect, monkeypatch)
    prefs = SqlitePrefs(db_path, timeout=0) if blocking_sql else SqlitePrefs(db_path)
    (connection,) = opened
    assert connection.autocommit is True
    busy_timeout = connection.execute("PRAGMA busy_timeout").fetchone()
    assert busy_timeout == ((0,) if blocking_sql else (5000,))
    if stored == _OLD:
        _save(prefs, "failed", stored)

    with closing(sqlite3.connect(db_path, timeout=0, autocommit=True)) as other:
        for statement in blocking_sql:
            other.execute(statement).fetchall()
        if not blocking_sql:
            connection.set_progress_handler(lambda: 1, 10)
        with pytest.raises(sqlite3.OperationalError, match="locked" if blocking_sql else "interr"):
            _save(prefs, "failed", _NEW)
        connection.set_progress_handler(None, 0)

        assert not connection.in_transaction
        assert prefs.get("failed", "grid") == stored
        if blocking_sql:
            other.execute(_INSERT_OLD.format("other"))
            other.execute("COMMIT")
    _write_at_once(db_path, _INSERT_OLD.format("third"))
    _save(prefs, "next", _NEW)
    prefs.close()

    expected = [stored, _OLD if blocking_sql else GridPrefs(), _OLD, _NEW]
    assert _reopened(db_path, "failed", "other", "third", "next") == expected


class _InterruptSchemaProxy:
    """A connection whose first statement is interrupted before SQLite runs it."""

    def __init__(self, connection: sqlite3.Connection) -> None:
        self.close = connection.close

    def execute(self, _sql: str) -> None:
        raise KeyboardInterrupt


@pytest.mark.parametrize(
    ("wrap", "error"),
    [
        (None, sqlite3.OperationalError),
        (_InterruptSchemaProxy, KeyboardInterrupt),
    ],
    ids=["schema-busy", "schema-interrupted"],
)
def test_failed_schema_init_publishes_nothing_and_closes_connection(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    wrap: type[_InterruptSchemaProxy] | None,
    error: type[BaseException],
) -> None:
    db_path = tmp_path / "grid_prefs.sqlite"
    with closing(sqlite3.connect(db_path, timeout=0, autocommit=True)) as other:
        for statement in ("CREATE TABLE seed (id)", "BEGIN", "SELECT * FROM seed"):
            other.execute(statement).fetchall()
        opened = _wrap_connect(sqlite3.connect, monkeypatch, wrap)
        with pytest.raises(error):
            SqlitePrefs(db_path, timeout=0)
        other.execute("COMMIT")

        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            opened[0].execute("SELECT 1")
        assert other.execute("SELECT name FROM sqlite_schema").fetchall() == [("seed",)]
    _write_at_once(db_path, "INSERT INTO seed VALUES (1)")


class _Interleaving:
    """Pauses the first store call inside SQLite until the second one waits; no use may overlap."""

    def __init__(self, pause_at: str) -> None:
        self._pause_at = pause_at
        self._active = 0
        self.armed = False
        self.paused = threading.Event()
        self.contended = threading.Event()

    @contextmanager
    def step(self, name: str) -> Generator[None]:
        self._active += 1
        try:
            if self._active > 1:
                self.contended.set()
                raise AssertionError(f"{name} overlaps another use of the connection")
            if self.armed and name == self._pause_at and not self.paused.is_set():
                self.paused.set()
                assert self.contended.wait(10)
            yield
        finally:
            self._active -= 1


class _ProbedLock:
    """A real lock that reports when a caller has to wait for it."""

    def __init__(self, contended: threading.Event) -> None:
        self._lock = threading.Lock()
        self._contended = contended

    def __enter__(self) -> None:
        if not self._lock.acquire(blocking=False):
            self._contended.set()
            self._lock.acquire()

    def __exit__(self, *_: object) -> None:
        self._lock.release()


class _CursorProxy:
    def __init__(self, cursor: sqlite3.Cursor, interleaving: _Interleaving) -> None:
        self._cursor = cursor
        self._interleaving = interleaving

    def fetchone(self) -> object:
        with self._interleaving.step("fetchone"):
            return self._cursor.fetchone()


class _ConnProxy:
    def __init__(self, connection: sqlite3.Connection, interleaving: _Interleaving) -> None:
        self._connection = connection
        self._interleaving = interleaving

    def execute(self, sql: str, parameters: tuple[str | None, ...] = ()) -> _CursorProxy:
        with self._interleaving.step("execute"):
            return _CursorProxy(self._connection.execute(sql, parameters), self._interleaving)

    def close(self) -> None:
        with self._interleaving.step("close"):
            self._connection.close()


@pytest.mark.parametrize(
    ("first", "second"),
    [("save", "save"), ("save", "get"), ("save", "close"), ("get", "close")],
    ids=["save-vs-save", "save-vs-get", "save-vs-close", "get-vs-close"],
)
def test_lock_serializes_concurrent_get_save_and_close_across_threads(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, first: str, second: str
) -> None:
    db_path = tmp_path / "grid_prefs.sqlite"
    interleaving = _Interleaving("execute" if first == "save" else "fetchone")
    locks = SimpleNamespace(Lock=lambda: _ProbedLock(interleaving.contended))
    monkeypatch.setattr("contextunity.forge.dashboard.host.threading", locks)
    _wrap_connect(sqlite3.connect, monkeypatch, lambda real: _ConnProxy(real, interleaving))
    prefs = SqlitePrefs(db_path)
    _save(prefs, "first", _OLD)
    interleaving.armed = True

    def call(operation: str, subject: str) -> GridPrefs | None:
        if operation == "get":
            return prefs.get("first", "grid")
        return _save(prefs, subject, _NEW) if operation == "save" else prefs.close()

    with ThreadPoolExecutor(2) as pool:
        earlier = pool.submit(call, first, "first")
        assert interleaving.paused.wait(10)
        later = pool.submit(call, second, "second")
        results = [earlier.result(10), later.result(10)]
    if second != "close":
        prefs.close()
    monkeypatch.undo()

    assert results == [_OLD if first == "get" else None, _NEW if second == "get" else None]
    assert _reopened(db_path, "first", "second") == [
        _NEW if first == "save" else _OLD,
        _NEW if second == "save" else GridPrefs(),
    ]


def _no_dotenv(**_: object) -> None:
    return None


@pytest.fixture
def acme_client(monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient]:
    """A client of the production app whose operator token reads only tenant ``acme``."""
    monkeypatch.setattr("contextunity.core.config.factory.load_dotenv_chain", _no_dotenv)
    bearer, _, _ = mint_local_operator_token(platform_secret=_SECRET, allowed_tenants=("acme",))
    reset_core_config()
    set_config(ForgeConfig(local_mode=True, security=SharedSecurityConfig(platform_secret=_SECRET)))
    reset_signing_backend()
    yield TestClient(
        app, base_url="https://testserver", headers={"Authorization": f"Bearer {bearer}"}
    )
    reset_core_config()
    reset_config()
    reset_signing_backend()


async def test_chart_counts_a_failed_trace_only_in_the_measured_total(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, acme_client: TestClient
) -> None:
    storage = SqliteBrainStore(db_path=str(tmp_path / "chart.sqlite3"), vector_dim=8)
    for tenant in ("acme", "other"):
        trace = canonical_terminal_trace(tenant_id=tenant, agent_id="router:a", graph_name="rag")
        trace["terminal_status"] = trace["terminal_reason"] = "failed"
        redigest_terminal_trace(trace)
        await storage.finalize_execution_trace(terminal_trace=trace)
    brain = SqliteAdminStorageClient(storage)
    monkeypatch.setattr(_BRAIN_CLIENT, lambda: brain)
    summary = await brain.get_analytics_summary(tenant_id="acme")

    response = acme_client.get("/api/chart-data/")

    assert response.status_code == 200
    chart = response.json()
    assert chart == {"labels": chart["labels"], "total": [1]}
    assert summary["traces_per_hour"] == [{"hour": chart["labels"][0], "count": 1}]


@pytest.mark.parametrize(
    ("analytics", "expected"),
    [
        ({}, {"labels": [], "total": []}),
        ({"traces_per_hour": []}, {"labels": [], "total": []}),
        ({"traces_per_hour": "10:00"}, {"labels": [], "total": []}),
        (
            {"traces_per_hour": [{"hour": "10:00", "count": True}, {"hour": "11:00", "count": 3}]},
            {"labels": ["10:00", "11:00"], "total": [0, 3]},
        ),
        (None, {"labels": [], "total": []}),
    ],
    ids=["missing", "empty", "not-a-list", "two-hours", "brain-fails"],
)
def test_chart_reports_only_what_brain_measured(
    monkeypatch: pytest.MonkeyPatch,
    acme_client: TestClient,
    analytics: JsonDict | None,
    expected: JsonDict,
) -> None:
    class Brain:
        async def get_analytics_summary(self, *, tenant_id: str | None) -> JsonDict:
            assert tenant_id == "acme"
            if analytics is None:
                raise ConnectionError("Brain is offline")
            return analytics

        async def close(self) -> None:
            return None

    monkeypatch.setattr(_BRAIN_CLIENT, Brain)

    response = acme_client.get("/api/chart-data/")

    assert (response.status_code, response.json()) == (200, expected)
