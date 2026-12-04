"""Local state database directory resolution under the operator config directory."""

from __future__ import annotations

import stat
from pathlib import Path

import pytest
from contextunity.core.config import prepare_default_state_db, resolve_state_db_dir

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def isolated_state_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


def test_default_state_db_is_private_and_stays_inside_config_dir(tmp_path: Path) -> None:
    config_dir = tmp_path / "cfg"

    assert resolve_state_db_dir() == config_dir / "db"
    assert not config_dir.exists()

    target = prepare_default_state_db("svc/app.sqlite3")

    assert target == config_dir / "db" / "svc" / "app.sqlite3"
    for directory in (config_dir, config_dir / "db", config_dir / "db" / "svc"):
        assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert list((config_dir / "db" / "svc").iterdir()) == []
    assert not (tmp_path / "home").exists()


def test_existing_directories_keep_their_permissions(tmp_path: Path) -> None:
    config_dir = tmp_path / "cfg"
    config_dir.mkdir()
    config_dir.chmod(0o755)

    assert prepare_default_state_db("app.sqlite3") == prepare_default_state_db("app.sqlite3")

    assert stat.S_IMODE(config_dir.stat().st_mode) == 0o755
    assert stat.S_IMODE((config_dir / "db").stat().st_mode) == 0o700


def test_database_at_the_previous_default_path_is_not_used_or_modified(tmp_path: Path) -> None:
    previous_dir = tmp_path / "home" / ".contextunity"
    previous_dir.mkdir(parents=True)
    previous = previous_dir / "app_local.sqlite3"
    _ = previous.write_bytes(b"previous-layout database bytes")

    target = prepare_default_state_db("app.sqlite3")

    assert target == tmp_path / "cfg" / "db" / "app.sqlite3"
    assert not target.exists()
    assert [path.name for path in previous_dir.iterdir()] == ["app_local.sqlite3"]
    assert previous.read_bytes() == b"previous-layout database bytes"
