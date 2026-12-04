"""Forge service configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import ClassVar

from contextunity.core import get_contextunit_logger
from contextunity.core.config import (
    ServiceConfig,
    ServiceConfigRegistry,
    get_env,
    load_service_config,
    prepare_default_state_db,
)
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.operator_credentials import is_loopback_host
from contextunity.core.types import JsonDict
from pydantic import ConfigDict, Field, ValidationError

FORGE_PROJECT_ID: str = "contextforge"

logger = get_contextunit_logger(__name__)


class ForgeHttpTlsMode(StrEnum):
    """How Forge HTTP traffic is protected in transit (``FORGE_HTTP_TLS_MODE``)."""

    OFF = "off"
    NATIVE = "native"
    PROXY = "proxy"
    LOCAL_DEV_PLAINTEXT = "local-dev-plaintext"


class ForgeConfig(ServiceConfig):
    """ContextForge service configuration.

    Environment variables:
        CU_FORGE_BOOTSTRAP_BEARER: operator token for Forge background clients;
            never an HTTP browser-session credential (CLI sets it on `local up`)
        CU_BRAIN_GRPC_URL: Brain gRPC endpoint
        FORGE_SESSION_SECRET: optional Starlette cookie signing key (dev default built-in)
        FORGE_HTTP_HOST: Forge HTTP bind host (default 127.0.0.1)
        FORGE_HTTP_TLS_MODE: off | native | proxy | local-dev-plaintext (default off)
        FORGE_HTTP_TLS_CERT_FILE / FORGE_HTTP_TLS_KEY_FILE: PEM files for mode native
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(use_enum_values=True, extra="forbid")

    project_id: str = Field(
        default=FORGE_PROJECT_ID,
        description="Shield project id (contextforge)",
    )
    http_port: int = Field(default=8300, description="Starlette HTTP port")
    data_dir: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Explicit runtime data directory (Agent SQLite store, grid prefs); "
            "unset selects <config dir>/db/forge"
        ),
    )
    dashboard_password: str = Field(
        default="",
        description="Deprecated — ignored. Use CU_FORGE_BOOTSTRAP_BEARER.",
    )
    session_secret: str = Field(
        default="",
        description="Optional override for Starlette session cookies (production).",
    )

    http_host: str = Field(default="127.0.0.1", description="Starlette HTTP bind host")
    http_tls_mode: ForgeHttpTlsMode = Field(
        default=ForgeHttpTlsMode.OFF, description="Forge HTTP transport protection mode"
    )
    http_tls_cert_file: str = Field(default="", description="TLS certificate for mode native")
    http_tls_key_file: str = Field(default="", description="TLS private key for mode native")

    @property
    def session_signing_key(self) -> str:
        """Secret key for Starlette SessionMiddleware."""
        if self.session_secret.strip():
            return self.session_secret.strip()
        return "forge-dev-session"

    def state_db_path(self, name: str) -> Path:
        """Return the path of the Forge SQLite database file ``name``.

        An explicit ``data_dir`` is created when missing and returned joined
        with ``name``. Otherwise the path is ``<config dir>/db/forge/<name>`` in
        an owner-only directory.
        """
        if self.data_dir is None:
            return prepare_default_state_db(f"forge/{name}")
        directory = Path(self.data_dir)
        directory.mkdir(parents=True, exist_ok=True)
        return directory / name


def load_config(config_path: str | None = None) -> ForgeConfig:
    """Load forge config through the unified config loader.

    Raises:
        ConfigurationError: a file or env value fails ``ForgeConfig`` validation
            (field locations and reasons only; input values are not echoed).
    """
    extra: JsonDict = {}
    if v := get_env("FORGE_PROJECT_ID"):
        extra["project_id"] = v
    if v := get_env("FORGE_DATA_DIR"):
        extra["data_dir"] = v
    if v := get_env("FORGE_SESSION_SECRET"):
        extra["session_secret"] = v
    if v := get_env("FORGE_HTTP_HOST"):
        extra["http_host"] = v
    if v := get_env("FORGE_HTTP_TLS_MODE"):
        extra["http_tls_mode"] = v
    if v := get_env("FORGE_HTTP_TLS_CERT_FILE"):
        extra["http_tls_cert_file"] = v
    if v := get_env("FORGE_HTTP_TLS_KEY_FILE"):
        extra["http_tls_key_file"] = v

    try:
        return load_service_config(
            ForgeConfig,
            "forge",
            extra_env=extra,
            config_path=config_path,
        )
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        raise ConfigurationError(f"Invalid Forge configuration: {problems}") from None


@dataclass(frozen=True, slots=True)
class ForgeHttpPosture:
    """Resolved Forge HTTP serving posture shared by every launch path."""

    host: str
    https_only: bool
    ssl_certfile: str | None = None
    ssl_keyfile: str | None = None


def _require_readable_tls_file(path: str, env_name: str) -> str:
    if not (path and Path(path).is_file() and os.access(path, os.R_OK)):
        raise ConfigurationError(
            f"{env_name} must name a readable regular file when FORGE_HTTP_TLS_MODE=native."
        )
    return path


def resolve_http_posture(config: ForgeConfig) -> ForgeHttpPosture:
    """Resolve the Forge HTTP bind host, TLS files, and ``https_only`` from ``config``.

    Raises:
        ConfigurationError: the host is empty; a non-loopback host uses TLS mode ``off``,
            lacks ``FORGE_SESSION_SECRET``, or coexists with ``CU_FORGE_BOOTSTRAP_BEARER``;
            mode ``native`` lacks a readable cert and key; or TLS files are set outside
            mode ``native``.
    """
    host = config.http_host.strip()
    if not host:
        raise ConfigurationError("FORGE_HTTP_HOST must not be empty.")
    mode = ForgeHttpTlsMode(config.http_tls_mode)
    cert = config.http_tls_cert_file.strip()
    key = config.http_tls_key_file.strip()
    if mode is not ForgeHttpTlsMode.NATIVE and (cert or key):
        raise ConfigurationError(
            "FORGE_HTTP_TLS_CERT_FILE/FORGE_HTTP_TLS_KEY_FILE require FORGE_HTTP_TLS_MODE=native."
        )
    if not is_loopback_host(host):
        if mode is ForgeHttpTlsMode.OFF:
            raise ConfigurationError(
                "Forge HTTP refuses a non-loopback bind without TLS. Set FORGE_HTTP_TLS_MODE "
                "to native or proxy, local-dev-plaintext for explicit local development, "
                "or bind FORGE_HTTP_HOST=127.0.0.1."
            )
        if not config.session_secret.strip():
            raise ConfigurationError(
                "FORGE_SESSION_SECRET is required when Forge HTTP binds a non-loopback host. "
                "Bind FORGE_HTTP_HOST=127.0.0.1 for local development."
            )
        if get_env("CU_FORGE_BOOTSTRAP_BEARER"):
            raise ConfigurationError(
                "CU_FORGE_BOOTSTRAP_BEARER is loopback/local-only and cannot be used with "
                "a non-loopback Forge HTTP bind. Use browser login/callback or bind 127.0.0.1."
            )
    if mode is ForgeHttpTlsMode.NATIVE:
        return ForgeHttpPosture(
            host=host,
            https_only=True,
            ssl_certfile=_require_readable_tls_file(cert, "FORGE_HTTP_TLS_CERT_FILE"),
            ssl_keyfile=_require_readable_tls_file(key, "FORGE_HTTP_TLS_KEY_FILE"),
        )
    if mode is ForgeHttpTlsMode.LOCAL_DEV_PLAINTEXT:
        logger.warning(
            "Forge HTTP serves plaintext on %s (FORGE_HTTP_TLS_MODE=local-dev-plaintext); "
            "never use this mode outside local development.",
            host,
        )
    return ForgeHttpPosture(host=host, https_only=mode is ForgeHttpTlsMode.PROXY)


_registry = ServiceConfigRegistry(load_config)

get_config = _registry.get
set_config = _registry.set
reset_config = _registry.reset

__all__ = [
    "ForgeConfig",
    "ForgeHttpPosture",
    "ForgeHttpTlsMode",
    "get_config",
    "load_config",
    "reset_config",
    "resolve_http_posture",
    "set_config",
]
