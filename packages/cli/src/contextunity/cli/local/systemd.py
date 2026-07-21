"""Validated user-systemd lifecycle for the local foreground supervisor."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

from contextunity.cli.config import cli_fallback_dirs, get_project_root
from contextunity.core.config import get_env
from contextunity.core.config.paths import resolve_config_dir
from contextunity.core.exceptions import ConfigurationError

_PROFILE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}\Z")
_UNIT_RE = re.compile(r"contextunity-local@[^/]+\.service\Z")
_COMMAND_TIMEOUT_SECONDS = 2.0
_MAX_DIAGNOSTIC_BYTES = 4096


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


CommandRunner = Callable[[tuple[str, ...]], CommandResult]


def _default_command_runner(argv: tuple[str, ...]) -> CommandResult:
    try:
        completed = subprocess.run(
            argv,
            check=False,
            capture_output=True,
            text=True,
            timeout=_COMMAND_TIMEOUT_SECONDS,
        )
    except FileNotFoundError as exc:
        raise ConfigurationError(
            f"Required user-systemd command is unavailable: {argv[0]}",
            code="CONFIGURATION_ERROR",
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise ConfigurationError(
            f"User-systemd command timed out after {_COMMAND_TIMEOUT_SECONDS:g}s.",
            code="CONFIGURATION_ERROR",
        ) from exc
    return CommandResult(
        completed.returncode,
        completed.stdout[-_MAX_DIAGNOSTIC_BYTES:],
        completed.stderr[-_MAX_DIAGNOSTIC_BYTES:],
    )


def validate_local_profile_name(profile: str) -> str:
    """Reject profile names that cannot safely become a local unit instance."""
    if not _PROFILE_RE.fullmatch(profile):
        raise ConfigurationError("Local profile name is unsafe for user-systemd.", code="CONFIGURATION_ERROR")
    return profile


def _default_user_unit_dir() -> Path:
    xdg_config = get_env("XDG_CONFIG_HOME")
    base = Path(xdg_config).expanduser() if xdg_config else Path.home() / ".config"
    return base / "systemd" / "user"


class UserSystemdManager:
    """Own one profile-scoped unit without PID or system-manager fallbacks."""

    def __init__(
        self,
        *,
        command_runner: CommandRunner = _default_command_runner,
        unit_dir: Path | None = None,
        interpreter: Path | None = None,
        project_root: Path | None = None,
        config_dir: Path | None = None,
    ) -> None:
        self._command_runner = command_runner
        self._unit_dir = unit_dir
        self._interpreter = interpreter
        self._project_root = project_root
        self._config_dir = config_dir

    def start(self, profile: str) -> str:
        """Install, reload, verify and start the one exact user unit."""
        unit = self._unit_name(profile)
        fragment = self._fragment_path(create=True)
        interpreter, project_root, config_dir = self._render_inputs()
        self._atomic_write(fragment, self._render_unit(interpreter, project_root, config_dir))
        self._require_success(("systemctl", "--user", "daemon-reload"))
        self._verify_fragment(unit, fragment)
        self._require_success(("systemctl", "--user", "start", unit))
        return unit

    def status(self, profile: str) -> str:
        """Observe an existing exact unit without changing unit files or manager state."""
        unit = self.existing_unit(profile)
        result = self._run(("systemctl", "--user", "is-active", unit))
        value = result.stdout.strip()
        if value:
            return value
        self._raise_command_failure(("systemctl", "--user", "is-active", unit), result)

    def stop(self, profile: str) -> None:
        """Stop only an existing exact unit after verifying its fragment identity."""
        unit = self.existing_unit(profile)
        self._require_success(("systemctl", "--user", "stop", unit))

    def existing_unit(self, profile: str) -> str:
        """Return one validated existing unit without mutating fragment or manager state."""
        unit = self._unit_name(profile)
        self._verify_fragment(unit, self._fragment_path(create=False))
        return unit

    def _unit_name(self, profile: str) -> str:
        profile = validate_local_profile_name(profile)
        result = self._run(("systemd-escape", "--template=contextunity-local@.service", profile))
        if result.returncode != 0:
            self._raise_command_failure(("systemd-escape", "--template=contextunity-local@.service", profile), result)
        unit = result.stdout.strip()
        if not _UNIT_RE.fullmatch(unit):
            raise ConfigurationError("systemd-escape returned an unsafe local unit name.", code="CONFIGURATION_ERROR")
        return unit

    def _fragment_path(self, *, create: bool) -> Path:
        unit_dir = (self._unit_dir or _default_user_unit_dir()).expanduser()
        if create:
            unit_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not unit_dir.is_dir() or unit_dir.is_symlink():
            raise ConfigurationError(
                "User systemd unit directory is unavailable or unsafe.", code="CONFIGURATION_ERROR"
            )
        resolved_dir = unit_dir.resolve(strict=True)
        fragment = resolved_dir / "contextunity-local@.service"
        if fragment.exists() and fragment.is_symlink():
            raise ConfigurationError("Local user-systemd fragment must not be a symlink.", code="CONFIGURATION_ERROR")
        return fragment

    def _render_inputs(self) -> tuple[Path, Path, Path]:
        interpreter = (self._interpreter or Path(sys.executable)).resolve(strict=True)
        if not interpreter.is_file() or not os.access(interpreter, os.X_OK):
            raise ConfigurationError(
                "Current Python interpreter is not an executable file.", code="CONFIGURATION_ERROR"
            )
        project_root = (self._project_root or get_project_root()).resolve(strict=True)
        if not (project_root / "pyproject.toml").is_file() or not (project_root / "services").is_dir():
            raise ConfigurationError(
                "ContextUnity project root is invalid for user-systemd.", code="CONFIGURATION_ERROR"
            )
        config_dir = (self._config_dir or resolve_config_dir(fallback_dirs=cli_fallback_dirs())).expanduser().resolve()
        return interpreter, project_root, config_dir

    @staticmethod
    def _directive_value(value: Path) -> str:
        raw = str(value)
        if any(character in raw for character in "\r\n\x00"):
            raise ConfigurationError("Systemd path contains an unsafe control character.", code="CONFIGURATION_ERROR")
        return '"' + raw.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'

    @classmethod
    def _render_unit(cls, interpreter: Path, project_root: Path, config_dir: Path) -> str:
        executable = cls._directive_value(interpreter)
        working_directory = cls._directive_value(project_root)
        environment = cls._directive_value(config_dir)
        return "\n".join(
            (
                "[Unit]",
                "Description=ContextUnity local profile %i",
                "",
                "[Service]",
                "Type=simple",
                f"WorkingDirectory={working_directory}",
                f"Environment=CU_CONFIG_DIR={environment}",
                f"ExecStart={executable} -m contextunity.cli.main local up --profile %I",
                "StandardOutput=journal",
                "StandardError=journal",
                "Restart=on-failure",
                "RestartSec=2s",
                "KillMode=mixed",
                "TimeoutStopSec=30s",
                "",
                "[Install]",
                "WantedBy=default.target",
                "",
            )
        )

    @staticmethod
    def _atomic_write(path: Path, content: str) -> None:
        if path.exists() and path.is_symlink():
            raise ConfigurationError("Local user-systemd fragment must not be a symlink.", code="CONFIGURATION_ERROR")
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            try:
                os.chmod(temporary, 0o600)
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)

    def _verify_fragment(self, unit: str, expected: Path) -> None:
        result = self._run(("systemctl", "--user", "show", "--property=FragmentPath", "--value", unit))
        if result.returncode != 0:
            self._raise_command_failure(
                ("systemctl", "--user", "show", "--property=FragmentPath", "--value", unit), result
            )
        actual = Path(result.stdout.strip()).expanduser()
        try:
            actual = actual.resolve(strict=True)
        except OSError as exc:
            raise ConfigurationError(
                "User-systemd returned an unavailable fragment path.", code="CONFIGURATION_ERROR"
            ) from exc
        if actual != expected.resolve(strict=True):
            raise ConfigurationError(
                "User-systemd unit fragment does not match the validated local fragment.", code="CONFIGURATION_ERROR"
            )

    def _require_success(self, argv: tuple[str, ...]) -> None:
        result = self._run(argv)
        if result.returncode != 0:
            self._raise_command_failure(argv, result)

    def _run(self, argv: tuple[str, ...]) -> CommandResult:
        return self._command_runner(argv)

    @staticmethod
    def _raise_command_failure(argv: tuple[str, ...], result: CommandResult) -> NoReturn:
        detail = (result.stderr or result.stdout).strip()
        suffix = f": {detail}" if detail else ""
        raise ConfigurationError(
            f"User-systemd command failed ({' '.join(argv)}){suffix}",
            code="CONFIGURATION_ERROR",
        )


__all__ = ["CommandResult", "UserSystemdManager", "validate_local_profile_name"]
