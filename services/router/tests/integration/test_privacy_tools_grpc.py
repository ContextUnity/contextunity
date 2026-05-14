"""Integration tests for privacy_tools gRPC path.

Uses in-process async gRPC Zero server (FakeZeroHandler) to verify
the dual-mode RPC path end-to-end.
"""

from __future__ import annotations

import grpc.aio
import pytest
import pytest_asyncio
from contextunity.core import contextunit_pb2
from contextunity.core.exceptions import PlatformServiceError
from google.protobuf import struct_pb2
from google.protobuf.json_format import MessageToDict


class FakeZeroHandler(grpc.GenericRpcHandler):
    """In-process Zero that handles Anonymize, Deanonymize, ScanPII, DestroySession."""

    def __init__(self):
        self._sessions: dict[str, dict[str, str]] = {}

    def service(self, handler_call_details):
        method = handler_call_details.method
        handlers = {
            "/contextunity.zero.ZeroService/Anonymize": self._anonymize,
            "/contextunity.zero.ZeroService/Deanonymize": self._deanonymize,
            "/contextunity.zero.ZeroService/ScanPII": self._scan_pii,
            "/contextunity.zero.ZeroService/DestroySession": self._destroy_session,
        }
        handler = handlers.get(method)
        if handler is None:
            return None
        return grpc.unary_unary_rpc_method_handler(
            handler,
            request_deserializer=contextunit_pb2.ContextUnit.FromString,
            response_serializer=contextunit_pb2.ContextUnit.SerializeToString,
        )

    def _anonymize(self, request, context):
        payload = MessageToDict(request.payload)
        text = payload.get("prompt", "")
        session_id = payload.get("sessionId", payload.get("session_id", ""))
        anonymized = text.replace("user@example.com", "EM_abc1")
        entities = 1 if "user@example.com" in text else 0
        self._sessions[session_id] = {"EM_abc1": "user@example.com"}
        resp = contextunit_pb2.ContextUnit()
        s = struct_pb2.Struct()
        s.update(
            {
                "anonymized_text": anonymized,
                "entities_masked": entities,
                "entity_types": ["email"] if entities else [],
                "session_id": session_id,
                "persona_injected": False,
            }
        )
        resp.payload.CopyFrom(s)
        return resp

    def _deanonymize(self, request, context):
        payload = MessageToDict(request.payload)
        text = payload.get("text", "")
        session_id = payload.get("sessionId", payload.get("session_id", ""))
        mapping = self._sessions.get(session_id, {})
        restored = text
        for token, original in mapping.items():
            restored = restored.replace(token, original)
        resp = contextunit_pb2.ContextUnit()
        s = struct_pb2.Struct()
        s.update({"restored_text": restored})
        resp.payload.CopyFrom(s)
        return resp

    def _scan_pii(self, request, context):
        payload = MessageToDict(request.payload)
        text = payload.get("text", "")
        has_pii = "@" in text or "380" in text
        resp = contextunit_pb2.ContextUnit()
        s = struct_pb2.Struct()
        s.update(
            {
                "contains_pii": has_pii,
                "entities_found": 1 if has_pii else 0,
                "entity_types": ["email"] if has_pii else [],
            }
        )
        resp.payload.CopyFrom(s)
        return resp

    def _destroy_session(self, request, context):
        payload = MessageToDict(request.payload)
        session_id = payload.get("sessionId", payload.get("session_id", ""))
        self._sessions.pop(session_id, None)
        resp = contextunit_pb2.ContextUnit()
        s = struct_pb2.Struct()
        s.update({"status": "destroyed"})
        resp.payload.CopyFrom(s)
        return resp


@pytest.fixture()
def zero_handler():
    return FakeZeroHandler()


@pytest_asyncio.fixture()
async def zero_server(unused_tcp_port, zero_handler):
    """Start an async in-process gRPC server with FakeZeroHandler."""
    server = grpc.aio.server()
    server.add_generic_rpc_handlers([zero_handler])
    endpoint = f"127.0.0.1:{unused_tcp_port}"
    server.add_insecure_port(endpoint)
    await server.start()
    yield endpoint
    await server.stop(grace=0)


@pytest.fixture(autouse=True)
def _reset_global_stub():
    """Reset the global _grpc_stub singleton between tests."""
    import contextunity.router.modules.tools.privacy_tools as module

    module._grpc_stub = None
    yield
    module._grpc_stub = None


@pytest.fixture(autouse=True)
def _patch_tls(monkeypatch):
    monkeypatch.setattr("contextunity.core.grpc_utils.tls_enabled", lambda: False)


@pytest.fixture(autouse=True)
def _patch_auth_context(monkeypatch):
    """Provide a fake auth context so _grpc_call doesn't need CU_PROJECT_SECRET."""
    from types import SimpleNamespace

    fake_ctx = SimpleNamespace(token_string="fake-test-token")
    monkeypatch.setattr(
        "contextunity.core.authz.context.get_auth_context",
        lambda: fake_ctx,
    )


def _patch_zero_url(monkeypatch, url: str):
    """Set zero_url in config for test."""
    from types import SimpleNamespace

    monkeypatch.setattr(
        "contextunity.router.core.get_core_config",
        lambda: SimpleNamespace(zero_url=url),
    )


class TestUseRpcModeIntegration:
    def test_with_zero_url_returns_true(self, zero_server, monkeypatch):
        _patch_zero_url(monkeypatch, zero_server)
        from contextunity.router.modules.tools.privacy_tools import _use_rpc

        assert _use_rpc() is True


class TestGrpcCallIntegration:
    @pytest.mark.asyncio
    async def test_anonymize_clean_text(self, zero_server, monkeypatch):
        _patch_zero_url(monkeypatch, zero_server)
        from contextunity.router.modules.tools.privacy_tools import _grpc_call

        result = await _grpc_call(
            "Anonymize",
            {
                "prompt": "Hello world",
                "session_id": "s1",
            },
        )
        assert result["anonymized_text"] == "Hello world"
        assert result["entities_masked"] == 0

    @pytest.mark.asyncio
    async def test_anonymize_with_pii(self, zero_server, monkeypatch):
        _patch_zero_url(monkeypatch, zero_server)
        from contextunity.router.modules.tools.privacy_tools import _grpc_call

        result = await _grpc_call(
            "Anonymize",
            {
                "prompt": "Contact user@example.com",
                "session_id": "s2",
            },
        )
        assert "EM_abc1" in result["anonymized_text"]
        assert result["entities_masked"] == 1

    @pytest.mark.asyncio
    async def test_scan_pii_detects_email(self, zero_server, monkeypatch):
        _patch_zero_url(monkeypatch, zero_server)
        from contextunity.router.modules.tools.privacy_tools import _grpc_call

        result = await _grpc_call("ScanPII", {"text": "test@mail.com"})
        assert result["contains_pii"] is True

    @pytest.mark.asyncio
    async def test_scan_pii_no_pii(self, zero_server, monkeypatch):
        """Clean text → contains_pii=False."""
        _patch_zero_url(monkeypatch, zero_server)
        from contextunity.router.modules.tools.privacy_tools import _grpc_call

        result = await _grpc_call("ScanPII", {"text": "Hello world"})
        assert result["contains_pii"] is False
        assert result["entities_found"] == 0

    @pytest.mark.asyncio
    async def test_error_payload_raises_platform_error(self, zero_server, monkeypatch):
        """When Zero returns {"error": ...}, _grpc_call raises PlatformServiceError."""
        _patch_zero_url(monkeypatch, zero_server)
        import contextunity.router.modules.tools.privacy_tools as module

        original_stub = module._get_grpc_stub()

        class ErrorReturningStub:
            async def Anonymize(self, req, metadata=None):
                from contextunity.core import ContextUnit, contextunit_pb2

                error_unit = ContextUnit(payload={"error": "session expired"})
                return error_unit.to_protobuf(contextunit_pb2)

        module._grpc_stub = ErrorReturningStub()
        try:
            with pytest.raises(PlatformServiceError, match="session expired"):
                await module._grpc_call("Anonymize", {"prompt": "test"})
        finally:
            module._grpc_stub = original_stub


class TestAnonymizeDeanonymizeRoundTrip:
    @pytest.mark.asyncio
    async def test_round_trip(self, zero_server, monkeypatch):
        _patch_zero_url(monkeypatch, zero_server)
        from contextunity.router.modules.tools.privacy_tools import _grpc_call

        anon = await _grpc_call(
            "Anonymize",
            {
                "prompt": "Email: user@example.com",
                "session_id": "rt-1",
            },
        )
        assert "EM_abc1" in anon["anonymized_text"]
        assert "user@example.com" not in anon["anonymized_text"]

        restored = await _grpc_call(
            "Deanonymize",
            {
                "text": anon["anonymized_text"],
                "session_id": "rt-1",
            },
        )
        assert "user@example.com" in restored["restored_text"]


class TestDestroySession:
    @pytest.mark.asyncio
    async def test_destroy_completes(self, zero_server, monkeypatch):
        _patch_zero_url(monkeypatch, zero_server)
        from contextunity.router.modules.tools.privacy_tools import _grpc_call

        result = await _grpc_call("DestroySession", {"session_id": "dead-session"})
        assert result["status"] == "destroyed"
