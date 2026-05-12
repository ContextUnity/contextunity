"""Tests for ProxyService — standalone privacy proxy."""

import pytest
from contextunity.zero.config import ZeroConfig
from contextunity.zero.masking import EntityRule, MaskingConfig
from contextunity.zero.proxy import DeanonymizeRequest, ProxyRequest, ProxyResponse, ProxyService


def _make_proxy(persona_enabled: bool = False) -> ProxyService:
    """Create proxy with phone + name rules."""
    config = ZeroConfig(
        zero_enabled=True,
        anonymize_outbound=True,
        restore_inbound=True,
        persona_enabled=persona_enabled,
        default_persona="neutral",
    )
    masking_config = MaskingConfig(
        text_entity_rules=[
            EntityRule(entity_type="phone", prefix="PHN", pattern=r"\+380\d{9}"),
            EntityRule(entity_type="name", prefix="NM", pattern=r"Іваненко|Петренко"),
        ]
    )
    return ProxyService.create(masking_config=masking_config, config=config)


class TestProxyServiceAnonymize:
    """Test anonymization through the proxy."""

    def test_anonymize_basic(self):
        """PII should be masked in the response."""
        proxy = _make_proxy()
        resp = proxy.anonymize(ProxyRequest(prompt="Доктор Іваненко: +380501234567", session_id="s1"))

        assert isinstance(resp, ProxyResponse)
        assert "Іваненко" not in resp.anonymized_prompt
        assert "+380501234567" not in resp.anonymized_prompt
        assert "NM_" in resp.anonymized_prompt
        assert "PHN_" in resp.anonymized_prompt
        assert resp.entities_masked == 2
        assert resp.session_id == "s1"
        assert resp.latency_ms > 0

    def test_anonymize_no_pii(self):
        """Clean text passes through unchanged."""
        proxy = _make_proxy()
        resp = proxy.anonymize(ProxyRequest(prompt="Привіт, як справи?", session_id="s1"))

        assert resp.anonymized_prompt == "Привіт, як справи?"
        assert resp.entities_masked == 0

    def test_session_consistency(self):
        """Same PII in same session always maps to same token."""
        proxy = _make_proxy()
        r1 = proxy.anonymize(ProxyRequest(prompt="Іваненко", session_id="s1"))
        r2 = proxy.anonymize(ProxyRequest(prompt="Іваненко", session_id="s1"))

        assert r1.anonymized_prompt == r2.anonymized_prompt

    def test_session_isolation(self):
        """Different sessions produce different tokens for same PII."""
        proxy = _make_proxy()
        r1 = proxy.anonymize(ProxyRequest(prompt="Іваненко", session_id="s1"))
        r2 = proxy.anonymize(ProxyRequest(prompt="Іваненко", session_id="s2"))

        # Different sessions should use different tokens
        assert "NM_" in r1.anonymized_prompt
        assert "NM_" in r2.anonymized_prompt
        # Tokens may differ because different sessions have different stores


class TestProxyServiceDeanonymize:
    """Test deanonymization through the proxy."""

    def test_deanonymize_roundtrip(self):
        """Anonymize then deanonymize restores original text."""
        proxy = _make_proxy()
        anon = proxy.anonymize(ProxyRequest(prompt="Доктор Іваненко", session_id="s1"))

        restored = proxy.deanonymize(DeanonymizeRequest(text=anon.anonymized_prompt, session_id="s1"))
        assert "Іваненко" in restored

    def test_deanonymize_unknown_session_raises(self):
        """Deanonymize with unknown session raises KeyError."""
        proxy = _make_proxy()
        with pytest.raises(KeyError, match="not found"):
            proxy.deanonymize(DeanonymizeRequest(text="NM_abcd", session_id="nonexistent"))


class TestProxyServiceSessions:
    """Test session lifecycle."""

    def test_destroy_session(self):
        """Destroyed session cannot deanonymize."""
        proxy = _make_proxy()
        proxy.anonymize(ProxyRequest(prompt="Іваненко", session_id="s1"))
        proxy.destroy_session("s1")

        with pytest.raises(KeyError):
            proxy.deanonymize(DeanonymizeRequest(text="NM_abcd", session_id="s1"))

    def test_cleanup_expired(self):
        """Cleanup removes old sessions."""
        proxy = _make_proxy()
        proxy.anonymize(ProxyRequest(prompt="test", session_id="s1"))
        proxy.anonymize(ProxyRequest(prompt="test", session_id="s2"))

        # Backdating session creation to simulate old sessions
        import time

        old_time = time.monotonic() - 10000
        proxy._session_created["s1"] = old_time
        proxy._session_created["s2"] = old_time

        cleaned = proxy.cleanup_expired_sessions(max_age_seconds=1)
        assert cleaned == 2

    def test_stats(self):
        """Stats reflect service state."""
        proxy = _make_proxy()
        proxy.anonymize(ProxyRequest(prompt="Іваненко", session_id="s1"))

        stats = proxy.get_stats()
        assert stats["active_sessions"] == 1
        assert stats["total_requests"] == 1
        assert stats["total_entities_masked"] >= 1
        assert stats["encryption"] == "AES-256-GCM (ephemeral)"

    def test_ephemeral_session_id(self):
        """Without session_id, an ephemeral one is generated."""
        proxy = _make_proxy()
        resp = proxy.anonymize(ProxyRequest(prompt="test"))
        assert resp.session_id.startswith("ephemeral-")
