"""Unit tests for privacy_tools: _use_rpc mode detection and PrivacyResult schema.

gRPC integration tests are in tests/integration/test_privacy_tools_grpc.py.
"""

from __future__ import annotations

import pytest
from contextunity.core.exceptions import ConfigurationError

from contextunity.router.modules.tools.schemas import PrivacyResult


class TestUseRpcMode:
    def test_no_zero_url_returns_false(self, monkeypatch):
        from types import SimpleNamespace

        monkeypatch.setattr(
            "contextunity.router.core.get_core_config",
            lambda: SimpleNamespace(
                zero_url="",
                router=SimpleNamespace(brain_index_tools=False),
            ),
        )
        from contextunity.router.modules.tools.privacy_tools import _use_rpc

        assert _use_rpc() is False


class TestGrpcCallNoStub:
    @pytest.mark.asyncio
    async def test_raises_when_no_stub(self, monkeypatch):
        from types import SimpleNamespace

        monkeypatch.setattr(
            "contextunity.router.core.get_core_config",
            lambda: SimpleNamespace(
                zero_url="",
                router=SimpleNamespace(brain_index_tools=False),
            ),
        )
        import contextunity.router.modules.tools.privacy_tools as module

        module._grpc_stub = None
        monkeypatch.setattr("contextunity.core.grpc_utils.tls_enabled", lambda: False)
        fake_ctx = SimpleNamespace(token_string="fake-test-token")
        monkeypatch.setattr(
            "contextunity.core.authz.context.get_auth_context",
            lambda: fake_ctx,
        )
        from contextunity.router.modules.tools.privacy_tools import _grpc_call

        with pytest.raises(ConfigurationError, match="not configured"):
            await _grpc_call("Anonymize", {"prompt": "hello"})


class TestPrivacyResult:
    def test_anonymize_result(self):
        result = PrivacyResult(
            success=True,
            anonymized_text="masked",
            entities_masked=2,
            entity_types=["name", "phone"],
            session_id="s1",
            persona_injected=False,
        )
        assert result["anonymized_text"] == "masked"
        assert result["entities_masked"] == 2

    def test_scan_result(self):
        result = PrivacyResult(
            success=True,
            contains_pii=True,
            entities_found=1,
            entity_types=["email"],
        )
        assert result["contains_pii"] is True
        assert result["entities_found"] == 1
