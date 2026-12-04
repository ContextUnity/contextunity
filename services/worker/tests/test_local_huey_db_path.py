"""Local Worker factory opens its SqliteHuey queue in the config-dir ``db`` directory."""

from __future__ import annotations

import sqlite3
import stat
from contextlib import closing
from pathlib import Path

import pytest
from contextunity.core.config.models import RedisConfig, SharedSecurityConfig
from contextunity.worker import local
from contextunity.worker.config import WorkerConfig

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "previous_bytes",
    [None, b"previous-layout queue bytes"],
    ids=["empty_home", "previous_default_file_present"],
)
async def test_create_local_worker_opens_huey_queue_in_config_db_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    unused_tcp_port: int,
    previous_bytes: bytes | None,
) -> None:
    monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    previous = tmp_path / "home" / ".contextunity" / "worker_local.sqlite3"
    if previous_bytes is not None:
        previous.parent.mkdir(parents=True)
        _ = previous.write_bytes(previous_bytes)
    config = WorkerConfig(
        shield_url="",
        port=unused_tcp_port,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        security=SharedSecurityConfig(platform_secret="test-secret-1234"),
    )
    monkeypatch.setattr(local, "get_config", lambda: config)

    server = await local.create_local_worker()
    await server.stop(grace=None)

    db_dir = tmp_path / "cfg" / "db"
    with closing(sqlite3.connect(db_dir / "worker.sqlite3")) as db:
        tables = {str(row[0]) for row in db.execute("SELECT name FROM sqlite_master")}
        stored = db.execute("SELECT count(*) FROM kv").fetchall()
    assert {"kv", "schedule", "task"} <= tables
    assert stored == [(0,)]
    assert stat.S_IMODE(db_dir.stat().st_mode) == 0o700
    if previous_bytes is None:
        assert not (tmp_path / "home").exists()
    else:
        assert [path.name for path in previous.parent.iterdir()] == ["worker_local.sqlite3"]
        assert previous.read_bytes() == previous_bytes
