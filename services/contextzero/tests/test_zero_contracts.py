"""ContextZero service contract tests.

Moved from contextrouter — these tests belong with contextzero.
"""

from __future__ import annotations

# ============================================================================
# 8. ContextZero ProxyService Contract
# ============================================================================


class TestProxyServiceContract:
    """Verify ProxyService API matches documented contract."""

    def test_proxy_service_has_all_methods(self):
        """ProxyService must have anonymize, deanonymize, destroy_session, get_stats, cleanup_expired_sessions."""
        from contextzero import ProxyService

        required_methods = [
            "anonymize",
            "deanonymize",
            "destroy_session",
            "get_stats",
            "cleanup_expired_sessions",
        ]
        for method in required_methods:
            assert hasattr(ProxyService, method), f"ProxyService missing method: {method}"

    def test_proxy_request_fields(self):
        """ProxyRequest must have prompt, session_id, persona_name, metadata."""
        from contextzero import ProxyRequest

        req = ProxyRequest(prompt="test", session_id="s1", persona_name="analyst", metadata={"key": "val"})
        assert req.prompt == "test"
        assert req.session_id == "s1"
        assert req.persona_name == "analyst"
        assert req.metadata == {"key": "val"}

    def test_proxy_response_fields(self):
        """ProxyResponse must have anonymized_prompt, persona_injected, entities_masked, entity_types, session_id."""
        from contextzero import ProxyResponse

        resp = ProxyResponse(anonymized_prompt="test", entities_masked=3, entity_types=["phone"])
        assert resp.anonymized_prompt == "test"
        assert resp.entities_masked == 3
        assert resp.entity_types == ["phone"]
        assert resp.persona_injected is False

    def test_anonymize_returns_proxy_response(self):
        """ProxyService.anonymize() must return a ProxyResponse."""
        from contextzero import ProxyRequest, ProxyResponse, ProxyService
        from contextzero.masking import MaskingConfig

        svc = ProxyService.create(masking_config=MaskingConfig())
        resp = svc.anonymize(ProxyRequest(prompt="test text"))
        assert isinstance(resp, ProxyResponse)
        assert resp.session_id  # auto-generated if not provided

    def test_deanonymize_roundtrip(self):
        """anonymize → deanonymize must restore original text when no PII."""
        from contextzero import DeanonymizeRequest, ProxyRequest, ProxyService
        from contextzero.masking import MaskingConfig

        svc = ProxyService.create(masking_config=MaskingConfig())
        resp = svc.anonymize(ProxyRequest(prompt="no pii here", session_id="test-rt"))
        restored = svc.deanonymize(DeanonymizeRequest(text=resp.anonymized_prompt, session_id="test-rt"))
        assert "no pii here" in restored


class TestZeroExportConsistency:
    """Verify that all __all__ exports are actually importable."""

    def test_contextzero_exports(self):
        """Every item in contextzero.__all__ must be importable."""
        import contextzero

        for name in contextzero.__all__:
            assert hasattr(contextzero, name), f"contextzero.__all__ lists '{name}' but it's not importable"
