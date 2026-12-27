"""Forge SQLite state paths: config-dir default and explicit data_dir."""

from __future__ import annotations

import stat
from collections.abc import Iterator
from pathlib import Path

import pytest
from grid_view_spec.types.host import GridPrefs

from contextunity.forge.config import get_config, reset_config
from contextunity.forge.dashboard.host import close_default_sqlite_prefs, default_sqlite_prefs
from contextunity.forge.store.agents import default_store

_PREFS = GridPrefs(col_presets={"default": ["name"]}, searches=("kept",))
_DATABASES = ["agents.sqlite3", "grid_prefs.sqlite"]


@pytest.fixture(autouse=True)
def forge_stores_on_isolated_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("FORGE_DATA_DIR", raising=False)
    reset_config()
    close_default_sqlite_prefs()
    yield
    close_default_sqlite_prefs()
    reset_config()


def _open_default_stores() -> Path:
    """Open both Forge stores through their production factories; return the agents path."""
    with default_store() as agents:
        agents_path = agents.db_path
    default_sqlite_prefs().save(
        "operator", "agents", col_presets=_PREFS.col_presets, searches=_PREFS.searches
    )
    return agents_path


def test_default_forge_databases_live_in_private_config_db_dir(tmp_path: Path) -> None:
    forge_db_dir = tmp_path / "cfg" / "db" / "forge"

    assert _open_default_stores() == forge_db_dir / "agents.sqlite3"

    assert sorted(path.name for path in forge_db_dir.iterdir()) == _DATABASES
    for directory in (tmp_path / "cfg" / "db", forge_db_dir):
        assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert not (tmp_path / "home").exists()


def test_databases_at_the_previous_default_paths_are_not_used_or_modified(tmp_path: Path) -> None:
    previous_dir = tmp_path / "home" / ".contextunity" / "forge"
    previous_dir.mkdir(parents=True)
    for name in _DATABASES:
        _ = (previous_dir / name).write_bytes(b"previous-layout forge bytes")

    assert _open_default_stores() == tmp_path / "cfg" / "db" / "forge" / "agents.sqlite3"

    assert sorted(path.name for path in previous_dir.iterdir()) == _DATABASES
    for name in _DATABASES:
        assert (previous_dir / name).read_bytes() == b"previous-layout forge bytes"


def test_explicit_data_dir_wins_over_the_config_dir_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    explicit = tmp_path / "explicit"
    monkeypatch.setenv("FORGE_DATA_DIR", str(explicit))
    reset_config()

    assert get_config().data_dir == str(explicit)
    assert _open_default_stores() == explicit / "agents.sqlite3"

    assert sorted(path.name for path in explicit.iterdir()) == _DATABASES
    assert not (tmp_path / "cfg").exists()
    assert not (tmp_path / "home").exists()
