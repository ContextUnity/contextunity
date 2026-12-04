"""Local Brain SQLite path: config-dir default and explicit override."""

from __future__ import annotations

import stat
from collections.abc import Iterator
from pathlib import Path

import pytest

from contextunity.brain.core.config import get_core_config, reset_core_config
from contextunity.brain.storage.sqlite import SqliteBrainStore

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def brain_config_on_isolated_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CU_BRAIN_SQLITE_PATH", raising=False)
    reset_core_config()
    yield
    reset_core_config()


def _open_configured_store() -> SqliteBrainStore:
    """Open the store the way ``create_local_brain`` does."""
    return SqliteBrainStore(db_path=get_core_config().sqlite_path, vector_dim=8)


def test_default_store_lives_in_private_config_db_dir(tmp_path: Path) -> None:
    config_dir, home = tmp_path / "cfg", tmp_path / "home"

    store = _open_configured_store()

    assert store.db_path == config_dir / "db" / "brain.sqlite3"
    assert store.db_path.is_file()
    assert stat.S_IMODE((config_dir / "db").stat().st_mode) == 0o700
    assert not home.exists()


def test_database_at_the_previous_default_path_is_not_used_or_modified(tmp_path: Path) -> None:
    previous = tmp_path / "home" / ".contextunity" / "brain_local.sqlite3"
    previous.parent.mkdir(parents=True)
    _ = previous.write_bytes(b"previous-layout brain bytes")

    store = _open_configured_store()

    assert store.db_path == tmp_path / "cfg" / "db" / "brain.sqlite3"
    assert store.db_path.is_file()
    assert [path.name for path in previous.parent.iterdir()] == ["brain_local.sqlite3"]
    assert previous.read_bytes() == b"previous-layout brain bytes"


def test_explicit_sqlite_path_wins_over_the_config_dir_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    explicit = tmp_path / "explicit" / "brain.sqlite3"
    monkeypatch.setenv("CU_BRAIN_SQLITE_PATH", str(explicit))
    reset_core_config()

    store = _open_configured_store()

    assert store.db_path == explicit
    assert explicit.is_file()
    assert not (tmp_path / "cfg").exists()
    assert not (tmp_path / "home").exists()
