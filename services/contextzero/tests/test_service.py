"""Tests for ContextZero gRPC service."""

import pytest
from contextcore import context_unit_pb2
from contextzero.masking import MaskingConfig
from contextzero.proxy import ProxyService
from contextzero.service import ZeroServicer


class FakeContext:
    """Minimal gRPC context stub for testing."""

    def __init__(self):
        self.code = None
        self.details = None

    def set_code(self, code):
        self.code = code

    def set_details(self, details):
        self.details = details


def _make_request(payload: dict) -> context_unit_pb2.ContextUnit:
    """Build a ContextUnit request with the given payload.

    Uses Pydantic ContextUnit → protobuf, matching the production code path.
    """
    from contextcore import ContextUnit

    unit = ContextUnit(
        payload=payload,
        provenance=["test:zero_service"],
    )
    return unit.to_protobuf(context_unit_pb2)


def _parse_response(unit_pb: context_unit_pb2.ContextUnit) -> dict:
    """Extract payload from a ContextUnit response via Pydantic parsing."""
    from contextcore import ContextUnit

    unit = ContextUnit.from_protobuf(unit_pb)
    return unit.payload or {}


@pytest.fixture
def servicer():
    """Create a ZeroServicer with default config."""
    proxy = ProxyService.create(masking_config=MaskingConfig())
    return ZeroServicer(proxy=proxy)


class TestAnonymize:
    """Test the Anonymize RPC."""

    def test_basic_anonymize(self, servicer):
        ctx = FakeContext()
        req = _make_request({"prompt": "Доктор Іваненко, тел. +380501234567"})
        resp = servicer.Anonymize(req, ctx)
        data = _parse_response(resp)

        assert data.get("session_id")  # Auto-generated session
        assert ctx.code is None  # No error

    def test_anonymize_missing_prompt(self, servicer):
        ctx = FakeContext()
        req = _make_request({})
        servicer.Anonymize(req, ctx)
        assert ctx.code is not None  # Error set

    def test_anonymize_with_session(self, servicer):
        ctx = FakeContext()
        req = _make_request({"prompt": "test", "session_id": "my-session"})
        resp = servicer.Anonymize(req, ctx)
        data = _parse_response(resp)
        assert data.get("session_id") == "my-session"


class TestDeanonymize:
    """Test the Deanonymize RPC."""

    def test_roundtrip(self, servicer):
        ctx = FakeContext()
        # First anonymize
        req = _make_request({"prompt": "Тел. +380501234567", "session_id": "rt-test"})
        resp = servicer.Anonymize(req, ctx)
        anon_data = _parse_response(resp)

        # Then deanonymize
        ctx2 = FakeContext()
        anon_text = anon_data.get("anonymized_prompt", "")
        req2 = _make_request(
            {
                "text": anon_text,
                "session_id": "rt-test",
            }
        )
        resp2 = servicer.Deanonymize(req2, ctx2)
        deanon_data = _parse_response(resp2)

        assert ctx2.code is None
        assert "restored_text" in deanon_data

    def test_missing_session(self, servicer):
        ctx = FakeContext()
        req = _make_request({"text": "some text"})
        servicer.Deanonymize(req, ctx)
        assert ctx.code is not None


class TestScanPII:
    """Test the ScanPII RPC."""

    def test_scan_clean_text(self, servicer):
        ctx = FakeContext()
        req = _make_request({"text": "Hello world"})
        resp = servicer.ScanPII(req, ctx)
        data = _parse_response(resp)

        assert ctx.code is None
        pii_key = "contains_pii"
        assert isinstance(data.get(pii_key), bool)


class TestDestroySession:
    """Test the DestroySession RPC."""

    def test_destroy(self, servicer):
        # Create a session first
        ctx = FakeContext()
        servicer.Anonymize(_make_request({"prompt": "test", "session_id": "to-destroy"}), ctx)

        # Destroy it
        ctx2 = FakeContext()
        resp = servicer.DestroySession(_make_request({"session_id": "to-destroy"}), ctx2)
        data = _parse_response(resp)

        assert data.get("destroyed") is True
        assert ctx2.code is None


class TestGetStats:
    """Test the GetStats RPC."""

    def test_stats(self, servicer):
        ctx = FakeContext()
        resp = servicer.GetStats(_make_request({}), ctx)
        data = _parse_response(resp)

        assert ctx.code is None
        assert "active_sessions" in data
