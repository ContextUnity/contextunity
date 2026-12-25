"""Shield-backed Router prompt resolution over the public gRPC client."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from contextunity.core.authz.context import get_auth_context, reset_auth_context, set_auth_context
from contextunity.core.exceptions import TamperDetectedError
from contextunity.core.sdk.prompt_integrity import compute_prompt_version
from contextunity.router.core.config import reset_core_config, set_core_config
from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.cortex.prompt_source import resolve_node_prompt

from services.router.tests.unit.cortex.prompt_source_test_support import (
    CANONICAL_PROMPT,
    PROJECT_ID,
    TENANT_ID,
    _state,
    _token,
    verified_token_context,
)
from tests.integration_inproc.router_shield_client_grpc_support import (
    ShieldGrpcHarness,
    router_config_for_shield_harness,
    start_shield_grpc_harness,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]
__all__ = ["verified_token_context"]


PROMPT_WITH_TRAILING_NEWLINE = "Canonical Shield prompt\n"


@pytest.fixture
def shield_runtime(tmp_path: Path) -> Iterator[ShieldGrpcHarness]:
    harness = start_shield_grpc_harness(tmp_path)
    previous_auth_context = get_auth_context()
    try:
        harness.authorization(("shield:secrets:read",))
        set_core_config(router_config_for_shield_harness(harness.endpoint, harness.hmac_secret))
        yield harness
    finally:
        reset_core_config()
        if previous_auth_context is None:
            reset_auth_context()
        else:
            set_auth_context(previous_auth_context)
        harness.close()


def _seed_prompt(harness: ShieldGrpcHarness, path: str, prompt: str) -> None:
    asyncio.run(harness.seed_secret(path, prompt, tenant_id=TENANT_ID))


@pytest.mark.inproc
def test_shield_enabled_prompt_resolves_through_public_grpc_client(
    shield_runtime: ShieldGrpcHarness,
) -> None:
    _seed_prompt(shield_runtime, f"{PROJECT_ID}/prompts/planner", CANONICAL_PROMPT)

    assert resolve_node_prompt(_state(), "planner", "Injected manifest prompt") == CANONICAL_PROMPT
    assert shield_runtime.backend.read_requests == [(f"{PROJECT_ID}/prompts/planner", TENANT_ID)]


@pytest.mark.inproc
def test_shield_enabled_prompt_resolves_graph_scoped_path(
    shield_runtime: ShieldGrpcHarness,
) -> None:
    _seed_prompt(shield_runtime, f"{PROJECT_ID}/prompts/default/planner", CANONICAL_PROMPT)
    state = _state(graph_scoped=True)

    assert resolve_node_prompt(state, "planner", "Injected manifest prompt") == CANONICAL_PROMPT
    assert shield_runtime.backend.read_requests == [(f"{PROJECT_ID}/prompts/default/planner", TENANT_ID)]


@pytest.mark.inproc
def test_shield_enabled_prompt_preserves_trailing_newline(
    shield_runtime: ShieldGrpcHarness,
) -> None:
    _seed_prompt(
        shield_runtime,
        f"{PROJECT_ID}/prompts/planner",
        PROMPT_WITH_TRAILING_NEWLINE,
    )

    assert (
        resolve_node_prompt(
            _state(prompt_version=compute_prompt_version(PROMPT_WITH_TRAILING_NEWLINE)),
            "planner",
            None,
        )
        == PROMPT_WITH_TRAILING_NEWLINE
    )


@pytest.mark.inproc
def test_shield_enabled_prompt_selects_active_tenant_through_grpc(
    shield_runtime: ShieldGrpcHarness,
) -> None:
    _seed_prompt(shield_runtime, f"{PROJECT_ID}/prompts/planner", CANONICAL_PROMPT)

    token_ref = set_current_access_token(_token(tenants=("tenant-a", "tenant-b")))
    try:
        assert (
            resolve_node_prompt(
                _state(token_tenants=("tenant-a", "tenant-b"), metadata_tenant_id=TENANT_ID),
                "planner",
                "Injected manifest prompt",
            )
            == CANONICAL_PROMPT
        )
    finally:
        reset_current_access_token(token_ref)
    assert shield_runtime.backend.read_requests == [(f"{PROJECT_ID}/prompts/planner", TENANT_ID)]


@pytest.mark.inproc
def test_shield_enabled_missing_prompt_projects_grpc_failure_as_tamper(
    shield_runtime: ShieldGrpcHarness,
) -> None:
    with pytest.raises(TamperDetectedError, match="no canonical prompt"):
        resolve_node_prompt(_state(), "planner", "Injected manifest prompt")


@pytest.mark.inproc
def test_shield_enabled_prompt_version_mismatch_projects_tamper(
    shield_runtime: ShieldGrpcHarness,
) -> None:
    _seed_prompt(shield_runtime, f"{PROJECT_ID}/prompts/planner", CANONICAL_PROMPT)

    with pytest.raises(TamperDetectedError, match="prompt_version mismatch"):
        resolve_node_prompt(_state(prompt_version="deadbeef"), "planner", None)


@pytest.mark.inproc
def test_shield_enabled_missing_prompt_version_projects_tamper(
    shield_runtime: ShieldGrpcHarness,
) -> None:
    _seed_prompt(shield_runtime, f"{PROJECT_ID}/prompts/planner", CANONICAL_PROMPT)

    with pytest.raises(TamperDetectedError, match="missing prompt_version"):
        resolve_node_prompt(_state(prompt_version=None), "planner", None)
