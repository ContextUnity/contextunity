"""Brain database script configuration regressions."""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path
from types import ModuleType
from uuid import uuid4

import pytest

SCRIPTS_DIR = Path(__file__).parents[1] / "scripts"


def _load_script(script_name: str) -> ModuleType:
    script_path = SCRIPTS_DIR / script_name
    module_name = f"brain_{script_path.stem}_{uuid4().hex}"
    spec = importlib.util.spec_from_file_location(module_name, script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(module_name, None)
    return module


@pytest.mark.parametrize("script_name", ["init_brain.py", "init_db.py"])
def test_initializer_uses_canonical_postgres_dsn_for_alembic(
    monkeypatch: pytest.MonkeyPatch,
    script_name: str,
) -> None:
    upgrade_calls: list[tuple[str, str]] = []
    alembic = ModuleType("alembic")
    command = ModuleType("alembic.command")
    config = ModuleType("alembic.config")

    def upgrade(alembic_config: object, revision: str) -> None:
        del alembic_config
        upgrade_calls.append((os.environ["POSTGRES_DSN"], revision))

    class Config:
        def __init__(self, path: str) -> None:
            self.path = path

    setattr(command, "upgrade", upgrade)
    setattr(config, "Config", Config)
    setattr(alembic, "command", command)
    setattr(alembic, "config", config)
    monkeypatch.setitem(sys.modules, "alembic", alembic)
    monkeypatch.setitem(sys.modules, "alembic.command", command)
    monkeypatch.setitem(sys.modules, "alembic.config", config)
    monkeypatch.setenv("POSTGRES_DSN", "postgresql://canonical-dsn")
    monkeypatch.setattr(sys, "argv", [script_name])

    _load_script(script_name).main()

    assert upgrade_calls == [("postgresql://canonical-dsn", "head")]
    assert os.environ["POSTGRES_DSN"] == "postgresql://canonical-dsn"


@pytest.mark.parametrize("script_name", ["init_brain.py", "init_db.py"])
def test_initializers_reject_dsn_flag(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    script_name: str,
) -> None:
    monkeypatch.setenv("POSTGRES_DSN", "postgresql://canonical-dsn")
    monkeypatch.setattr(sys, "argv", [script_name, "--dsn", "postgresql://flag-dsn"])

    with pytest.raises(SystemExit) as exit_error:
        _load_script(script_name).main()

    assert exit_error.value.code == 2
    assert "unrecognized arguments: --dsn" in capsys.readouterr().err


def test_prune_blackboard_rejects_dsn_flag_before_selecting_target(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The prune target is resolved only from the canonical configuration."""
    monkeypatch.setenv("POSTGRES_DSN", "postgresql://canonical-dsn")
    monkeypatch.setattr(sys, "argv", ["prune_blackboard.py", "--dsn", "postgresql://flag-dsn"])

    with pytest.raises(SystemExit) as exit_error:
        _load_script("prune_blackboard.py").main()

    assert exit_error.value.code == 2
    assert "unrecognized arguments: --dsn" in capsys.readouterr().err
