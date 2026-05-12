"""Tests for PrivacyMiddleware — the Router integration layer."""

import pytest
from contextunity.zero.config import ZeroConfig
from contextunity.zero.masking import EntityRule, MaskingConfig
from contextunity.zero.middleware import PrivacyMiddleware


class TestPrivacyMiddlewareSync:
    """Test sync convenience methods."""

    def test_anonymize_passthrough(self):
        """Without rules, text passes through."""
        mw = PrivacyMiddleware.from_config()
        result = mw.anonymize("Hello world")
        assert result.text == "Hello world"

    def test_anonymize_masks_pii(self):
        """With rules, PII is masked."""
        config = MaskingConfig(
            text_entity_rules=[
                EntityRule(entity_type="phone", prefix="PHN", pattern=r"\+380\d{9}"),
            ]
        )
        mw = PrivacyMiddleware.from_config(masking_config=config)
        result = mw.anonymize("Телефон: +380501234567")
        assert "+380501234567" not in result.text
        assert "PHN_" in result.text


class TestPrivacyMiddlewarePipeline:
    """Test the full async pipeline."""

    @pytest.mark.asyncio
    async def test_full_pipeline(self):
        """Test complete anonymize → LLM → deanonymize pipeline."""
        config = MaskingConfig(
            text_entity_rules=[
                EntityRule(entity_type="name", prefix="NM", pattern=r"Іваненко"),
            ]
        )
        zero_config = ZeroConfig(
            zero_enabled=True,
            anonymize_outbound=True,
            restore_inbound=True,
            persona_enabled=False,
        )
        mw = PrivacyMiddleware.from_config(masking_config=config, config=zero_config)

        # Mock LLM that echoes back the (masked) input
        async def mock_llm(prompt: str) -> str:
            # LLM sees tokens, not real names
            assert "Іваненко" not in prompt
            return f"Відповідь про {prompt.split('про ')[-1] if 'про ' in prompt else prompt}"

        response, ctx = await mw.process(
            prompt="Запитання про Іваненко",
            llm_call=mock_llm,
        )

        # Context should have audit trail
        assert ctx.original_prompt == "Запитання про Іваненко"
        assert "NM_" in ctx.anonymized_prompt
        assert "Іваненко" not in ctx.anonymized_prompt

    @pytest.mark.asyncio
    async def test_pipeline_with_persona(self):
        """Test pipeline with persona injection."""
        zero_config = ZeroConfig(
            zero_enabled=True,
            persona_enabled=True,
            default_persona="professional",
        )
        mw = PrivacyMiddleware.from_config(config=zero_config)

        async def mock_llm(prompt: str) -> str:
            # Should see persona system prompt
            assert "professional" in prompt.lower() or "formal" in prompt.lower() or "advisor" in prompt.lower()
            return "Professional response"

        response, ctx = await mw.process(
            prompt="What is the best approach?",
            llm_call=mock_llm,
        )

        assert ctx.persona is not None
        assert ctx.persona.name == "professional"
        assert response == "Professional response"

    @pytest.mark.asyncio
    async def test_pipeline_disabled(self):
        """When anonymization is disabled, text passes through."""
        zero_config = ZeroConfig(
            zero_enabled=False,
            anonymize_outbound=False,
            restore_inbound=False,
            persona_enabled=False,
        )
        mw = PrivacyMiddleware.from_config(config=zero_config)

        async def mock_llm(prompt: str) -> str:
            return f"Echo: {prompt}"

        response, ctx = await mw.process(
            prompt="Raw text with PII",
            llm_call=mock_llm,
        )

        assert response == "Echo: Raw text with PII"
        assert ctx.anonymization is None

    @pytest.mark.asyncio
    async def test_stats(self):
        """Verify stats are populated."""
        mw = PrivacyMiddleware.from_config()

        async def mock_llm(prompt: str) -> str:
            return "OK"

        await mw.process(prompt="test", llm_call=mock_llm)

        stats = mw.get_stats()
        assert "anonymizer" in stats
        assert stats["anonymizer"]["anonymize_calls"] == 1
