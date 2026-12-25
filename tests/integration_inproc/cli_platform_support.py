"""Brain, Router and operator-credential fixtures for the platform CLI command tests.

The Typer commands run ``asyncio.run()`` on the test thread, so each server runs
on its own background loop through ``serve_in_thread``.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from contextunity.core.types import JsonDict

from tests.integration_inproc.brain.harness import BrainHarness
from tests.integration_inproc.router.harness import RouterHarness
from tests.integration_inproc.threaded_server import serve_in_thread

SECRET = "cli-platform-secret"
GRAPH = "cli-test-project:coder"


@asynccontextmanager
async def _serve_brain() -> AsyncGenerator[str]:
    """Brain with the environment's feature gates, verifying the CLI platform secret."""
    from contextunity.brain.core.config import get_core_config
    from contextunity.core.config.models import RedisConfig, SharedSecurityConfig

    config = get_core_config().model_copy(
        update={
            "local_mode": True,
            "redis": RedisConfig(enabled=False),
            "security": SharedSecurityConfig(platform_secret=SECRET),
        }
    )
    async with BrainHarness(config=config) as harness:
        yield harness.address


@pytest.fixture
def brain_grpc_addr(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> Iterator[str]:
    """Real in-process Brain gRPC server; Synapses and UDB are enabled unless parametrized ``False``."""
    from contextunity.brain.core.config import reset_core_config as reset_brain_config

    gates = "true" if getattr(request, "param", True) else "false"
    monkeypatch.setenv("CU_BRAIN_SYNAPSES_ENABLED", gates)
    monkeypatch.setenv("CU_BRAIN_UDB_ENABLED", gates)
    reset_brain_config()
    try:
        with serve_in_thread(_serve_brain) as address:
            yield address
    finally:
        reset_brain_config()


@asynccontextmanager
async def _serve_router() -> AsyncGenerator[RouterHarness]:
    from contextunity.core.config.models import RedisConfig, SharedSecurityConfig
    from contextunity.router.core.config import RouterConfig

    config = RouterConfig(
        local_mode=True,
        redis=RedisConfig(enabled=False),
        security=SharedSecurityConfig(platform_secret=SECRET),
    )
    async with RouterHarness(config=config, redis_mode="disabled") as harness:
        yield harness


def _coder_bundle() -> JsonDict:
    """One direct-output tool graph that needs no model."""
    return {
        "project_id": "cli-test-project",
        "allowed_tenants": ["cli-platform"],
        "default_graph": "coder",
        "graph": {
            "coder": {
                "nodes": [
                    {
                        "name": "extract",
                        "type": "tool",
                        "tool_binding": "router_extract_query",
                        "config": {"output_mode": "direct"},
                    }
                ],
                "edges": [
                    {"from_node": "__start__", "to_node": "extract"},
                    {"from_node": "extract", "to_node": "__end__"},
                ],
            }
        },
        "policy": {},
    }


async def _register_coder_graph(router: RouterHarness) -> None:
    from contextunity.core.signing import HmacBackend
    from contextunity.core.token_utils import serialize_token
    from contextunity.core.tokens import ProjectBound, TokenBuilder

    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=("tools:register:cli-test-project",),
        project_binding=ProjectBound("cli-test-project"),
        allowed_tenants=("cli-platform",),
        ttl_s=3600.0,
    )
    bearer = serialize_token(token, backend=HmacBackend("cli-test-project", SECRET))
    response = await router.register_manifest(_coder_bundle(), raw_bearer=bearer)
    assert response["status"] == "ok"


@pytest.fixture
def router_grpc_addr(brain_grpc_addr: str, signed_local_token: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Production Router composition registered through its public gRPC contract."""
    from contextunity.core.config import get_core_config, reset_core_config
    from contextunity.core.config.models import RedisConfig

    monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain_grpc_addr)
    reset_core_config()
    monkeypatch.setattr(get_core_config(), "local_mode", True)
    monkeypatch.setattr(get_core_config(), "redis", RedisConfig(enabled=False))
    with serve_in_thread(_serve_router) as router:
        asyncio.run(_register_coder_graph(router))
        yield router.address


@pytest.fixture
def signed_local_token(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Real, HMAC-signed local platform-admin operator token string."""
    from contextunity.core.config import get_core_config, reset_core_config
    from contextunity.core.config.models import RedisConfig
    from contextunity.core.operator_auth import mint_local_operator_token
    from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend

    monkeypatch.setenv("CU_PLATFORM_SECRET", SECRET)
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    monkeypatch.setenv("CU_SHIELD_GRPC_URL", "")
    reset_core_config()
    monkeypatch.setattr(get_core_config(), "local_mode", True)
    monkeypatch.setattr(get_core_config(), "redis", RedisConfig(enabled=False))
    set_signing_backend(HmacBackend("platform", SECRET))
    bearer, _token, _exp = mint_local_operator_token(platform_secret=SECRET)
    yield bearer
    reset_signing_backend()
    reset_core_config()


@pytest.fixture
def stored_local_profile(signed_local_token: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A `local` platform-admin profile from the production login seam; yields the isolated CU_CONFIG_DIR."""
    from contextunity.cli.commands.local_auth import run_local_auth_login
    from contextunity.cli.config import reset_cli_config

    _ = signed_local_token
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    monkeypatch.setenv("CU_CONFIG_DIR", str(config_dir))
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(tmp_path / "credentials.json"))
    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.delenv("CU_OPERATOR_PROFILE", raising=False)
    monkeypatch.delenv("CU_PROFILE", raising=False)
    reset_cli_config()
    _ = run_local_auth_login(profile="local")
    yield config_dir
    reset_cli_config()


def scoped_bearer(
    *,
    permissions: tuple[str, ...],
    allowed_tenants: tuple[str, ...],
    project_id: str | None = None,
    user_id: str | None = None,
) -> str:
    """Mint a non-admin bearer scoped to specific permissions/tenants.

    Requires ``signed_local_token`` (or an equivalent fixture) to have
    already installed the process-global HMAC signing backend this uses.
    """
    from contextunity.core.signing import HmacBackend
    from contextunity.core.token_utils import serialize_token
    from contextunity.core.tokens import PlatformBound, ProjectBound, TokenBuilder

    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        allowed_tenants=allowed_tenants,
        project_binding=ProjectBound(project_id) if project_id is not None else PlatformBound(),
        user_id=user_id,
        ttl_s=3600.0,
    )
    return serialize_token(token, backend=HmacBackend(project_id or "platform", SECRET))
