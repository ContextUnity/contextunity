"""Behavioral tests for cortex.utils.pii — anonymize/deanonymize wrappers + PiiSession.

Tests cover:
  - pii_anonymize: dict result, str result, no tool, no text, error handling
  - pii_deanonymize: str result, empty str, dict result, error handling
  - PiiSession: hide_text, reveal_text, no-tool passthrough, hide_messages
  - _grpc_error_summary: details extraction
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from contextunity.core.exceptions import PlatformServiceError

from contextunity.router.cortex.utils.pii import (
    PiiSession,
    _grpc_error_summary,
    pii_anonymize,
    pii_deanonymize,
)

# ── Fake Tool ─────────────────────────────────────────────────────────────


def _make_tool(return_value):
    """Create a fake LangChain tool with ainvoke."""
    tool = AsyncMock()
    tool.ainvoke = AsyncMock(return_value=return_value)
    return tool


# ── _grpc_error_summary ──────────────────────────────────────────────────


class TestGrpcErrorSummary:
    def test_extracts_details(self):
        exc = Exception("raw")
        exc.details = lambda: "gRPC details string"
        assert _grpc_error_summary(exc) == "gRPC details string"

    def test_falls_back_to_str(self):
        exc = RuntimeError("fallback message")
        assert _grpc_error_summary(exc) == "fallback message"

    def test_none_details_falls_back(self):
        exc = Exception("raw")
        exc.details = lambda: None
        assert _grpc_error_summary(exc) == "raw"

    def test_dict_details_extracts_message(self):
        """PlatformServiceError has dict .details — must not crash."""
        exc = PlatformServiceError("error msg", service="zero")
        result = _grpc_error_summary(exc)
        assert isinstance(result, str)
        assert len(result) > 0


# ── pii_anonymize ─────────────────────────────────────────────────────────


class TestPiiAnonymize:
    @pytest.mark.asyncio
    async def test_dict_result_returns_anonymized_text(self):
        tool = _make_tool({"anonymized_text": "masked", "entities_masked": 2})
        result = await pii_anonymize("hello John", tool=tool, session_id="s1")
        assert result == "masked"

    @pytest.mark.asyncio
    async def test_str_result_returned(self):
        tool = _make_tool("direct-string")
        result = await pii_anonymize("text", tool=tool, session_id="s1")
        assert result == "direct-string"

    @pytest.mark.asyncio
    async def test_no_tool_returns_original(self):
        result = await pii_anonymize("text", tool=None, session_id="s1")
        assert result == "text"

    @pytest.mark.asyncio
    async def test_empty_text_returns_original(self):
        tool = _make_tool("should not be called")
        result = await pii_anonymize("", tool=tool, session_id="s1")
        assert result == ""

    @pytest.mark.asyncio
    async def test_no_session_returns_original(self):
        tool = _make_tool("should not be called")
        result = await pii_anonymize("text", tool=tool, session_id="")
        assert result == "text"

    @pytest.mark.asyncio
    async def test_os_error_wrapped_as_platform_error(self):
        """OSError from tool → wrapped in PlatformServiceError."""
        tool = _make_tool(None)
        tool.ainvoke.side_effect = OSError("connection refused")
        with pytest.raises(PlatformServiceError):
            await pii_anonymize("text", tool=tool, session_id="s1")

    @pytest.mark.asyncio
    async def test_unexpected_format_raises(self):
        """Tool returns unexpected type → PlatformServiceError."""
        tool = _make_tool(42)  # Not dict or str
        with pytest.raises(PlatformServiceError, match="unexpected format"):
            await pii_anonymize("text", tool=tool, session_id="s1")


# ── pii_deanonymize ──────────────────────────────────────────────────────


class TestPiiDeanonymize:
    @pytest.mark.asyncio
    async def test_str_result_returned(self):
        tool = _make_tool("restored text")
        result = await pii_deanonymize("masked", tool=tool, session_id="s1")
        assert result == "restored text"

    @pytest.mark.asyncio
    async def test_empty_str_returns_original(self):
        """Empty string from tool → return original text."""
        tool = _make_tool("   ")
        result = await pii_deanonymize("original", tool=tool, session_id="s1")
        assert result == "original"

    @pytest.mark.asyncio
    async def test_no_tool_returns_original(self):
        result = await pii_deanonymize("masked", tool=None, session_id="s1")
        assert result == "masked"

    @pytest.mark.asyncio
    async def test_unexpected_format_raises(self):
        """Non-str result → PlatformServiceError."""
        tool = _make_tool(42)
        with pytest.raises(PlatformServiceError, match="unexpected format"):
            await pii_deanonymize("text", tool=tool, session_id="s1")

    @pytest.mark.asyncio
    async def test_os_error_wrapped_as_platform_error(self):
        """OSError from tool → wrapped in PlatformServiceError."""
        tool = _make_tool(None)
        tool.ainvoke.side_effect = OSError("connection refused")
        with pytest.raises(PlatformServiceError):
            await pii_deanonymize("text", tool=tool, session_id="s1")


# ── PiiSession ────────────────────────────────────────────────────────────


class TestPiiSession:
    @pytest.mark.asyncio
    async def test_hide_text(self):
        anon_tool = _make_tool({"anonymized_text": "hidden", "entities_masked": 1})
        session = PiiSession([], "s1", anon_tool, None)
        result = await session.hide_text("hello John")
        assert result == "hidden"

    @pytest.mark.asyncio
    async def test_reveal_text(self):
        deanon_tool = _make_tool("revealed")
        session = PiiSession([], "s1", None, deanon_tool)
        result = await session.reveal_text("[PII_TOKEN]")
        assert result == "revealed"

    @pytest.mark.asyncio
    async def test_no_tool_passthrough(self):
        session = PiiSession([], "s1", None, None)
        assert await session.hide_text("text") == "text"
        assert await session.reveal_text("text") == "text"

    @pytest.mark.asyncio
    async def test_hide_messages_masks_human_only(self):
        from langchain_core.messages import AIMessage, HumanMessage

        anon_tool = _make_tool({"anonymized_text": "MASKED", "entities_masked": 1})
        session = PiiSession([], "s1", anon_tool, None)

        msgs = [
            HumanMessage(content="my name is John"),
            AIMessage(content="assistant reply"),
        ]
        result = await session.hide_messages(msgs)

        assert result[0].content == "MASKED"
        assert result[1].content == "assistant reply"  # Unchanged

    @pytest.mark.asyncio
    async def test_context_manager(self):
        session = PiiSession([], "s1", None, None)
        async with session as s:
            assert s is session

    @pytest.mark.asyncio
    async def test_hide_dict(self):
        anon_tool = _make_tool({"anonymized_text": '{"name":"[REDACTED]"}', "entities_masked": 1})
        session = PiiSession([], "s1", anon_tool, None)
        result = await session.hide_dict({"name": "John"})
        assert result == {"name": "[REDACTED]"}

    @pytest.mark.asyncio
    async def test_reveal_dict(self):
        deanon_tool = _make_tool('{"name":"John"}')
        session = PiiSession([], "s1", None, deanon_tool)
        result = await session.reveal_dict({"name": "[PII_TOKEN]"})
        assert result == {"name": "John"}

    @pytest.mark.asyncio
    async def test_reveal_dict_platform_error_returns_original(self):
        """PlatformServiceError during reveal_dict → graceful fallback."""
        deanon_tool = _make_tool(None)
        deanon_tool.ainvoke.side_effect = PlatformServiceError("zero down", service="zero")
        session = PiiSession([], "s1", None, deanon_tool)
        original = {"name": "[PII_TOKEN]"}
        result = await session.reveal_dict(original)
        assert result == original
