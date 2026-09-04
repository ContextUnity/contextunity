"""In-process public RegisterManifest gRPC contracts."""

from __future__ import annotations

import uuid

import grpc
import pytest
from contextunity.core import TokenBuilder
from contextunity.core.sdk.payload import get_str
from contextunity.core.signing import HmacBackend, set_signing_backend
from contextunity.router.core.config import RouterConfig

from tests.integration_inproc.router_registration_push_support import (
    RegistrationClient,
    registration_bundle,
    registration_router_config,
    registration_server,
    registration_signing_backend,
    token_builder,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_FIXTURES = (registration_signing_backend, registration_router_config, token_builder)


@pytest.mark.asyncio
async def test_register_manifest_projects_public_graph_and_tools(
    token_builder: TokenBuilder,
    registration_router_config: RouterConfig,
) -> None:
    project_id = f"registration-push-project-{uuid.uuid4().hex}"
    set_signing_backend(HmacBackend(project_id, "bootstrap-secret"))
    async with registration_server(registration_router_config) as addr:
        client = RegistrationClient(addr, token_builder)
        try:
            payload = await client.register(registration_bundle(project_id=project_id))
        finally:
            await client.close()

    assert get_str(payload, "status") == "ok"
    assert payload["hash_matched"] is False
    assert get_str(payload, "graph") == "registration-push-graph"
    assert payload["registered_tools"] == ["medical_lookup"]


@pytest.mark.asyncio
@pytest.mark.parametrize("forbidden_key", ["project_secret", "tools", "secrets"])
async def test_register_manifest_rejects_secret_or_legacy_bundle_fields(
    forbidden_key: str,
    token_builder: TokenBuilder,
    registration_router_config: RouterConfig,
) -> None:
    bundle = registration_bundle()
    if forbidden_key == "project_secret":
        bundle[forbidden_key] = "not-a-registration-field"
    elif forbidden_key == "tools":
        bundle[forbidden_key] = []
    else:
        bundle[forbidden_key] = {"ROUTER_SECRET": "not-a-registration-field"}

    async with registration_server(registration_router_config) as addr:
        client = RegistrationClient(addr, token_builder)
        try:
            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await client.register(bundle)
        finally:
            await client.close()

    assert exc.value.code() is grpc.StatusCode.PERMISSION_DENIED


@pytest.mark.asyncio
@pytest.mark.parametrize("credential", ["missing", "foreign-project"])
async def test_register_manifest_fails_closed_for_missing_or_foreign_credentials(
    credential: str,
    token_builder: TokenBuilder,
    registration_router_config: RouterConfig,
) -> None:
    async with registration_server(registration_router_config) as addr:
        client = RegistrationClient(addr, token_builder)
        try:
            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await client.register(
                    registration_bundle(),
                    include_token=credential != "missing",
                    token_project_id="other-project"
                    if credential == "foreign-project"
                    else "registration-push-project",
                )
        finally:
            await client.close()

    assert exc.value.code() is grpc.StatusCode.PERMISSION_DENIED
