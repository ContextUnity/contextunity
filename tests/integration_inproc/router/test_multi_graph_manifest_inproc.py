"""Public multi-graph Router registration over a localhost gRPC boundary."""

from __future__ import annotations

import pytest
from contextunity.core import TokenBuilder
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_json_dict, get_json_dict_list, get_str
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import JsonDict

from tests.integration_inproc.router.harness import RouterHarness

_PROJECT_ID = "multi-graph-manifest-project"
_TENANT_ID = "multi-graph-manifest-tenant"


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.inproc
async def test_register_manifest_reads_back_each_declared_graph() -> None:
    """The public RegisterManifest RPC registers and exposes every declared graph."""
    bundle: JsonDict = {
        "project_id": _PROJECT_ID,
        "allowed_tenants": [_TENANT_ID],
        "default_graph": "matcher",
        "graph": {"matcher": {"builtin": "dispatcher"}, "gardener": {"builtin": "dispatcher"}},
        "policy": {},
    }
    async with RouterHarness(
        project_id=_PROJECT_ID, platform_secret="bootstrap-secret", redis_mode="disabled"
    ) as router:
        token = TokenBuilder().mint_root(
            user_ctx={},
            permissions=(
                Permissions.register(_PROJECT_ID),
                Permissions.ROUTER_INTROSPECT,
                Permissions.introspect(_PROJECT_ID),
            ),
            project_binding=ProjectBound(_PROJECT_ID),
            allowed_tenants=(_TENANT_ID,),
            user_id="multi-graph-registration-test",
            ttl_s=60.0,
        )
        registered = await router.register_manifest(bundle, token=token)
        readback = await router.introspect_registrations(_PROJECT_ID, token=token)

    assert get_str(registered, "status") == "ok"
    assert get_str(registered, "graph") == "matcher"
    projects = get_json_dict_list(readback, "projects")
    assert len(projects) == 1
    assert get_json_dict(projects[0], "graphs") == {
        "matcher": {"name": "matcher", "source": "builtin:dispatcher", "default": True},
        "gardener": {"name": "gardener", "source": "builtin:dispatcher"},
    }
