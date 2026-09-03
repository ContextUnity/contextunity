"""Public Router registration graph-identity transport contracts."""

from __future__ import annotations

from collections.abc import Callable
from uuid import uuid4

import grpc
import pytest
from contextunity.core import TokenBuilder
from contextunity.core.sdk.payload import get_json_dict, get_str
from contextunity.router.core.config import RouterConfig

from tests.integration_inproc.router_registration_push_support import (
    RegistrationClient,
    registration_bundle,
    registration_server,
)
from tests.integration_inproc.router_registration_push_support import (
    registration_router_config as _registration_router_config,
)
from tests.integration_inproc.router_registration_push_support import (
    registration_signing_backend as _registration_signing_backend,
)
from tests.integration_inproc.router_registration_push_support import (
    token_builder as _token_builder,
)

registration_router_config = _registration_router_config
registration_signing_backend = _registration_signing_backend
token_builder = _token_builder


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.inproc
async def test_public_registration_projects_default_graph_and_rejects_mismatched_graph_id(
    registration_router_config: RouterConfig,
    registration_signing_backend: Callable[[str], None],
    token_builder: TokenBuilder,
) -> None:
    """RegisterManifest projects map-key identity and denies a conflicting id."""
    project_id = f"registration-identity-{uuid4().hex}"
    registration_signing_backend(project_id)
    accepted_bundle = registration_bundle(project_id=project_id)

    async with registration_server(registration_router_config) as address:
        client = RegistrationClient(address, token_builder)
        try:
            accepted = await client.register(accepted_bundle)
            assert get_str(accepted, "graph") == "registration-push-graph"

            conflicting_bundle = registration_bundle(project_id=project_id)
            graph = get_json_dict(conflicting_bundle, "graph")
            graph_definition = get_json_dict(graph, "registration-push-graph")
            graph_definition["id"] = "different-graph"
            with pytest.raises(grpc.aio.AioRpcError) as rejected:
                await client.register(conflicting_bundle)
        finally:
            await client.close()

    assert rejected.value.code() is grpc.StatusCode.FAILED_PRECONDITION
    assert "does not match its map key" in (rejected.value.details() or "")
