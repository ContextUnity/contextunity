"""Typed adapters for Brain script and migration configuration tests."""

from __future__ import annotations

import runpy
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

from alembic.config import Config


@dataclass(frozen=True)
class UpgradeCall:
    config_path: str
    revision: str


@dataclass
class AlembicRecorder:
    upgrade_calls: list[UpgradeCall] = field(default_factory=list)

    def upgrade(self, alembic_config: Config, revision: str) -> None:
        """Capture one upgrade invocation through the typed injection boundary."""
        config_path = alembic_config.config_file_name
        if config_path is None:
            raise AssertionError("Brain scripts must provide an Alembic config path")
        self.upgrade_calls.append(UpgradeCall(config_path, revision))


type AlembicUpgrader = Callable[[Config, str], None]


@runtime_checkable
class InitializerMain(Protocol):
    """The public injection seam owned by the canonical initializer script."""

    def __call__(
        self,
        argv: Sequence[str] | None = None,
        *,
        upgrader: AlembicUpgrader,
    ) -> None: ...


def load_initializer(script_path: Path) -> InitializerMain:
    """Load the canonical initializer entrypoint without module-cache writes."""
    namespace = runpy.run_path(str(script_path))
    main = namespace.get("main")
    if not isinstance(main, InitializerMain):
        raise ValueError(f"{script_path} has no initializer injection seam")
    return main


@dataclass(frozen=True)
class ScriptResult:
    """Observable result of one isolated dynamic script invocation."""

    returncode: int
    stderr: str


def run_script(script_path: Path, *arguments: str) -> ScriptResult:
    """Invoke a script through the installed interpreter and real argument parser."""
    completed = subprocess.run(
        (sys.executable, str(script_path), *arguments),
        check=False,
        capture_output=True,
        text=True,
    )
    return ScriptResult(returncode=completed.returncode, stderr=completed.stderr)
