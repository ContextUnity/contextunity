"""Operator state paths — config directory, credentials file, and local database directory."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from contextunity.core.config.env import get_env, load_dotenv_chain

_CONFIG_DIR_ENV_KEYS: tuple[str, ...] = ("CU_CONFIG_DIR", "CONTEXTUNITY_CONFIG_DIR")
_OPERATOR_PROFILE_ENV_KEYS: tuple[str, ...] = ("CU_OPERATOR_PROFILE", "CU_PROFILE")


def default_operator_fallback_dirs() -> tuple[Path, ...]:
    """Config search dirs when ``CU_CONFIG_DIR`` is unset (cwd first)."""
    return (
        Path.cwd() / ".contextunity",
        Path.home() / ".contextunity",
    )


# Back-compat alias — prefer ``default_operator_fallback_dirs()`` (cwd is dynamic).
DEFAULT_OPERATOR_FALLBACK_DIRS = default_operator_fallback_dirs()


def resolve_config_dir(*, fallback_dirs: Sequence[Path] | None = None) -> Path:
    """Return the effective ContextUnity config/state directory.

    The nearest ``.env`` is loaded first (without overriding process env), then
    resolution follows:

    1. ``CU_CONFIG_DIR`` or ``CONTEXTUNITY_CONFIG_DIR`` env
    2. First existing directory in ``fallback_dirs`` (default: CWD/.contextunity, ~/.contextunity)
    3. ``~/.contextunity`` (default when nothing exists yet)
    """
    load_dotenv_chain()
    for key in _CONFIG_DIR_ENV_KEYS:
        raw = get_env(key)
        if raw:
            return Path(raw).expanduser()
    dirs = fallback_dirs if fallback_dirs is not None else default_operator_fallback_dirs()
    for directory in dirs:
        if directory.is_dir():
            return directory
    return Path.home() / ".contextunity"


def resolve_state_db_dir() -> Path:
    """Return ``{resolve_config_dir()}/db``, the home of local service databases.

    The path is computed on every call and nothing is created on disk.
    """
    return resolve_config_dir() / "db"


def prepare_default_state_db(relative_path: str) -> Path:
    """Return the default local database path ``{resolve_state_db_dir()}/{relative_path}``.

    Creates the parent directory and its missing ancestors with owner-only mode
    ``0o700``; directories that already exist keep their current permissions.
    The database file itself is not created. Callers use this only when no
    explicit database path is configured.
    """
    target = resolve_state_db_dir() / relative_path
    missing: list[Path] = []
    current = target.parent
    while not current.exists():
        missing.append(current)
        current = current.parent
    for directory in reversed(missing):
        directory.mkdir(mode=0o700, exist_ok=True)
    return target


def resolve_credentials_path(*, fallback_dirs: Sequence[Path] | None = None) -> Path:
    """Return the operator credentials file path.

    The nearest ``.env`` is loaded first (without overriding process env), then
    resolution follows:

    1. ``CU_OPERATOR_CREDENTIALS`` env (explicit file)
    2. ``{resolve_config_dir()}/credentials.json``
    """
    load_dotenv_chain()
    explicit = get_env("CU_OPERATOR_CREDENTIALS")
    if explicit:
        return Path(explicit).expanduser()
    return resolve_config_dir(fallback_dirs=fallback_dirs) / "credentials.json"


def resolve_operator_profile(*, default: str = "local") -> str:
    """Active credentials profile name (``local`` when unset)."""
    for key in _OPERATOR_PROFILE_ENV_KEYS:
        raw = get_env(key)
        if raw:
            return raw
    return default


__all__ = [
    "DEFAULT_OPERATOR_FALLBACK_DIRS",
    "default_operator_fallback_dirs",
    "prepare_default_state_db",
    "resolve_config_dir",
    "resolve_credentials_path",
    "resolve_operator_profile",
    "resolve_state_db_dir",
]
