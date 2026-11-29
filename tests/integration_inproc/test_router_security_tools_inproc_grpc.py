"""Public Router Shield Scan contract over a typed grpc.aio boundary."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from contextunity.core.authz.context import VerifiedAuthContext, reset_auth_context, set_auth_context
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.types import ContextUnitPayload, is_object_dict
from contextunity.router.core.config.main import RouterConfig, reset_core_config, set_core_config
from contextunity.router.langchain_boundaries import invoke_tool_arun

from tests.integration_inproc.router_security_tools_grpc_support import ScanHarness

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.fixture(scope="module")
def scan_harness() -> Generator[ScanHarness]:
    harness = ScanHarness()
    harness.start()
    try:
        yield harness
    finally:
        harness.close()


@pytest.fixture(autouse=True)
def configured_remote_shield(scan_harness: ScanHarness) -> Generator[None]:
    set_core_config(RouterConfig(local_mode=True, shield_url=scan_harness.endpoint))
    try:
        yield
    finally:
        reset_core_config()


@pytest.fixture(autouse=True)
def attenuated_router_token() -> Generator[None]:
    token = ContextToken(
        token_id="router-shield-scan",
        project_binding=ProjectBound("router-project"),
        permissions=(Permissions.SHIELD_CHECK,),
        allowed_tenants=("tenant-a",),
        agent_id="node:router-project:planner",
    )
    set_auth_context(VerifiedAuthContext.from_token(token, "attenuated-router-token"))
    try:
        yield
    finally:
        reset_auth_context()


async def _invoke_public_scan(text: str) -> ContextUnitPayload:
    from contextunity.router.modules.tools.security_tools import shield_scan

    result = await invoke_tool_arun(shield_scan, {"text": text})
    assert is_object_dict(result)
    return result


class TestPublicShieldScanIntegration:
    @pytest.mark.asyncio
    async def test_typed_grpc_scan_preserves_clean_and_threat_decisions(self, scan_harness: ScanHarness) -> None:
        clean = await _invoke_public_scan("clean")
        threat = await _invoke_public_scan("threat")
        assert clean == {
            "success": True,
            "allowed": True,
            "blocked": False,
            "threats": [],
            "risk_score": 0.0,
            "severity": "LOW",
            "latency_ms": 1.5,
        }
        assert threat == {
            "success": True,
            "allowed": False,
            "blocked": True,
            "threats": [{"validator": "injection", "reason": "blocked", "severity": "CRITICAL"}],
            "risk_score": 0.9,
            "severity": "CRITICAL",
            "latency_ms": 1.5,
        }
        authorization = scan_harness.evidence.authorizations[-1:]
        assert len(authorization) == 1
        assert authorization[0][0].startswith("Bearer ")

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "text",
        [
            "metadata omitted",
            "missing allowed",
            "missing blocked",
            "invalid allowed",
            "invalid blocked",
            "missing risk",
            "missing severity",
            "contradictory decision",
            "malformed threats",
            "risk nan",
            "risk positive infinity",
            "risk negative infinity",
            "risk out of range",
            "negative risk",
            "negative latency",
            "latency nan",
            "latency positive infinity",
            "latency negative infinity",
            "invalid severity",
            "invalid threat severity",
            "threat missing severity",
            "threat unknown field",
            "unknown top level",
            "wrong allowed type",
            "wrong blocked type",
            "wrong risk type",
            "wrong severity type",
            "wrong latency type",
            "denied",
            "timeout",
        ],
    )
    async def test_typed_grpc_scan_fails_closed_for_invalid_or_denied_rpc_response(
        self, text: str, scan_harness: ScanHarness
    ) -> None:
        if text == "metadata omitted":
            reset_auth_context()
        result = await _invoke_public_scan(text)
        assert result == {"success": False, "allowed": False, "blocked": True}
        assert "never-expose" not in str(result)
        if text != "metadata omitted":
            assert scan_harness.evidence.texts[-1] == text

    @pytest.mark.asyncio
    async def test_typed_grpc_scan_fails_closed_when_configured_shield_is_unavailable(
        self, scan_harness: ScanHarness
    ) -> None:
        result = await _invoke_public_scan("transport")
        assert result == {"success": False, "allowed": False, "blocked": True}
        assert scan_harness.evidence.texts[-1] == "transport"

    @pytest.mark.asyncio
    async def test_typed_grpc_scan_fails_closed_without_in_process_fallback_when_unconfigured(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import contextunity.router.modules.tools.security_tools as security_tools

        monkeypatch.setattr(security_tools, "_grpc_stub", None)
        set_core_config(RouterConfig(local_mode=True, shield_url=""))
        result = await _invoke_public_scan("clean")
        assert result == {"success": False, "allowed": False, "blocked": True}
