"""Forge HTTP runtime registration lifecycle."""

from __future__ import annotations

import asyncio
import re
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.service_health.runtime import (
    get_service_runtime_handle,
    reset_service_runtime_registry,
)
from starlette.testclient import TestClient

from contextunity.forge import __main__ as forge_main
from contextunity.forge import app as app_module
from contextunity.forge.config import ForgeConfig, reset_config


@pytest.mark.asyncio
async def test_forge_lifespan_registers_closed_healthz_target_and_observes_cleanup(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    reset_service_runtime_registry()
    config = ForgeConfig.model_validate(
        {
            "local_mode": True,
            "host": "127.0.0.1",
            "http_port": 8300,
            "redis": {"enabled": True, "url": "redis://localhost:6379"},
        }
    )

    async def _heartbeat() -> None:
        await asyncio.Event().wait()

    heartbeat = asyncio.create_task(_heartbeat())
    register = AsyncMock(return_value=heartbeat)
    cleanup_observation = tmp_path / "sqlite-prefs-closed"

    def observe_cleanup() -> None:
        cleanup_observation.write_text("closed", encoding="utf-8")

    monkeypatch.setattr(app_module, "get_config", lambda: config)
    monkeypatch.setattr(app_module, "register_service", register)
    monkeypatch.setattr(app_module, "close_default_sqlite_prefs", observe_cleanup)

    async with app_module.lifespan(app_module.app):
        handle = get_service_runtime_handle("forge")
        assert handle is not None
        assert handle.identity.target.transport == "http"
        assert handle.identity.target.health_path == "/healthz"
        assert register.await_count == 1
        call = register.await_args
        assert call is not None
        assert call.kwargs["identity"] == handle.identity

    assert heartbeat.cancelled()
    assert cleanup_observation.read_text(encoding="utf-8") == "closed"
    assert get_service_runtime_handle("forge") is None


_POSTURE_ENV = (
    "FORGE_HTTP_HOST",
    "FORGE_HTTP_TLS_MODE",
    "FORGE_HTTP_TLS_CERT_FILE",
    "FORGE_HTTP_TLS_KEY_FILE",
    "FORGE_SESSION_SECRET",
    "CU_FORGE_BOOTSTRAP_BEARER",
    "CU_FORGE_CONFIG_FILE",
)
_SECRET = {"FORGE_SESSION_SECRET": "session-secret"}
_NATIVE = {
    "FORGE_HTTP_HOST": "0.0.0.0",
    "FORGE_HTTP_TLS_MODE": "native",
    "FORGE_HTTP_TLS_CERT_FILE": "{cert}",
    **_SECRET,
}


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, ("127.0.0.1", False, False)),
        (
            {"FORGE_HTTP_HOST": "localhost", "FORGE_HTTP_TLS_MODE": "proxy"},
            ("localhost", True, False),
        ),
        (
            {"FORGE_HTTP_HOST": "0.0.0.0", "FORGE_HTTP_TLS_MODE": "proxy", **_SECRET},
            ("0.0.0.0", True, False),
        ),
        (
            {"FORGE_HTTP_HOST": "0.0.0.0", "FORGE_HTTP_TLS_MODE": "local-dev-plaintext", **_SECRET},
            ("0.0.0.0", False, False),
        ),
        ({**_NATIVE, "FORGE_HTTP_TLS_KEY_FILE": "{key}"}, ("0.0.0.0", True, True)),
        ({"FORGE_HTTP_HOST": "0.0.0.0", **_SECRET}, "non-loopback bind without TLS"),
        (
            {"FORGE_HTTP_HOST": "::", "FORGE_HTTP_TLS_MODE": "off", **_SECRET},
            "non-loopback bind without TLS",
        ),
        ({"FORGE_HTTP_HOST": "0.0.0.0", "FORGE_HTTP_TLS_MODE": "proxy"}, "FORGE_SESSION_SECRET"),
        (
            {"FORGE_HTTP_HOST": "0.0.0.0", "FORGE_HTTP_TLS_MODE": "local-dev-plaintext"},
            "FORGE_SESSION_SECRET",
        ),
        (
            {
                "FORGE_HTTP_HOST": "0.0.0.0",
                "FORGE_HTTP_TLS_MODE": "proxy",
                "CU_FORGE_BOOTSTRAP_BEARER": "b",
                **_SECRET,
            },
            "CU_FORGE_BOOTSTRAP_BEARER",
        ),
        (_NATIVE, "FORGE_HTTP_TLS_KEY_FILE"),
        ({**_NATIVE, "FORGE_HTTP_TLS_KEY_FILE": "{missing}"}, "FORGE_HTTP_TLS_KEY_FILE"),
        (
            {**_NATIVE, "FORGE_HTTP_TLS_CERT_FILE": "{dir}", "FORGE_HTTP_TLS_KEY_FILE": "{key}"},
            "FORGE_HTTP_TLS_CERT_FILE",
        ),
        (
            {"FORGE_HTTP_TLS_MODE": "proxy", "FORGE_HTTP_TLS_CERT_FILE": "{cert}"},
            "require FORGE_HTTP_TLS_MODE=native",
        ),
        ({"FORGE_HTTP_TLS_MODE": "NATIVE"}, "http_tls_mode: Input should be"),
        ({"FORGE_HTTP_TLS_MODE": "bogus"}, "http_tls_mode: Input should be"),
    ],
)
def test_every_forge_launch_path_resolves_one_fail_closed_http_posture(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    env: dict[str, str],
    expected: tuple[str, bool, bool] | str,
) -> None:
    cert, key = tmp_path / "forge.crt", tmp_path / "forge.key"
    cert.write_text("cert", encoding="utf-8")
    key.write_text("key", encoding="utf-8")
    paths = {"cert": cert, "key": key, "dir": tmp_path, "missing": tmp_path / "absent.key"}
    for name in _POSTURE_ENV:
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value.format(**paths))
    monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["contextunity-forge"])
    uvicorn_calls: list[dict[str, object]] = []

    def skip_dotenv(*, max_parents: int = 8) -> None:
        del max_parents

    def record_uvicorn(target: str, **kwargs: object) -> None:
        assert target == "contextunity.forge.app:app"
        uvicorn_calls.append(kwargs)

    monkeypatch.setattr("contextunity.core.config.factory.load_dotenv_chain", skip_dotenv)
    monkeypatch.setattr("uvicorn.run", record_uvicorn)
    reset_config()
    try:
        if isinstance(expected, str):
            with pytest.raises(ConfigurationError, match=re.escape(expected)):
                _ = app_module.create_app()
            reset_config()
            with pytest.raises(SystemExit, match=re.escape(expected)):
                forge_main.main()
            assert uvicorn_calls == []
            return
        host, https_only, native = expected
        client = TestClient(app_module.create_app(), base_url="https://testserver")
        cookies = client.get("/login/").headers.get_list("set-cookie")
        assert {name.split("=", 1)[0] for name in cookies} >= {"session", "csrftoken"}
        assert all(("; secure" in c.lower()) is https_only for c in cookies)
        forge_main.main()
        assert uvicorn_calls == [
            {
                "host": host,
                "port": 8300,
                "reload": False,
                "ssl_certfile": str(cert) if native else None,
                "ssl_keyfile": str(key) if native else None,
            }
        ]
    finally:
        reset_config()
