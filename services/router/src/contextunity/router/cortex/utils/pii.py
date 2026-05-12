"""PII helpers — anonymize/deanonymize text around LLM calls.

These are thin wrappers around contextunity.zero tools that ensure:
- Graceful degradation (original text returned on failure)
- Consistent logging for debugging PII flow
- Proper handling of both dict and str responses from tools
"""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import PlatformServiceError
from langchain_core.messages import BaseMessage, HumanMessage
from langchain_core.runnables.config import RunnableConfig
from langchain_core.tools import BaseTool

logger = get_contextunit_logger(__name__)


def _grpc_error_summary(exc: Exception) -> str:
    """Extract a clean one-line summary from a gRPC AioRpcError."""
    details = getattr(exc, "details", lambda: None)()
    if details:
        return details
    return str(exc)


async def pii_anonymize(
    text: str,
    *,
    tool: BaseTool | None,
    session_id: str,
    config: RunnableConfig | None = None,
) -> str:
    """Anonymize text via Zero tool. Returns original on failure or if tool is None."""
    if not tool or not text or not session_id:
        return text
    try:
        result = await tool.ainvoke({"text": text, "session_id": session_id}, config=config)
        if isinstance(result, dict):
            anonymized = result.get("anonymized_text", text)
            entities = result.get("entities_masked", 0)
            if entities:
                logger.debug(
                    "pii_anonymize: masked %d entities (session=%s, len=%d→%d)",
                    entities,
                    session_id,
                    len(text),
                    len(anonymized),
                )
            return anonymized
        # Tool might return str directly (unlikely for anonymize)
        if isinstance(result, str):
            return result
    except (PlatformServiceError, OSError) as e:
        msg = _grpc_error_summary(e)
        logger.error("pii_anonymize FAILED: %s", msg)
        raise PlatformServiceError(
            message=f"contextunity.zero anonymization failed: {msg}",
            service="zero",
        ) from e

    raise PlatformServiceError(
        message="contextunity.zero anonymization failed: tool returned unexpected format",
        service="zero",
    )


async def pii_deanonymize(
    text: str,
    *,
    tool: BaseTool | None,
    session_id: str,
    config: RunnableConfig | None = None,
) -> str:
    """Deanonymize text via Zero tool. Returns original on failure or if tool is None."""
    if not tool or not text or not session_id:
        return text
    try:
        restored = await tool.ainvoke({"text": text, "session_id": session_id}, config=config)
        # Tool returns str (local and RPC modes)
        if isinstance(restored, str):
            if restored.strip():
                return restored
            logger.warning(
                "pii_deanonymize: tool returned empty string (session=%s)",
                session_id,
            )
            return text
        # Unexpected: tool returned dict (error response from gRPC wrapper?)
        if isinstance(restored, dict):
            logger.warning(
                "pii_deanonymize: got dict instead of str: %s (session=%s)",
                {k: str(v)[:80] for k, v in restored.items()},
                session_id,
            )
            # Try to extract restored text from a dict response
            if "restored_text" in restored:
                return restored["restored_text"]
            if "error" in restored:
                logger.exception(
                    "pii_deanonymize: Zero returned error: %s (session=%s)",
                    restored["error"],
                    session_id,
                )
            raise PlatformServiceError(
                message=f"contextunity.zero deanonymization failed: {restored.get('error', 'unknown error')}",
                service="zero",
            )
    except (PlatformServiceError, OSError) as e:
        msg = _grpc_error_summary(e)
        logger.error("pii_deanonymize FAILED: %s", msg)
        raise PlatformServiceError(
            message=f"contextunity.zero deanonymization failed: {msg}",
            service="zero",
        ) from e

    raise PlatformServiceError(
        message="contextunity.zero deanonymization failed: tool returned unexpected format",
        service="zero",
    )


__all__ = ["pii_anonymize", "pii_deanonymize", "PiiSession"]


class PiiSession:
    """Smart context manager for handling PII anonymization and deanonymization.

    It abstracts away the tracing and allows recursive structure traversal
    for automatic deanonymization of dictionaries and lists.

    Note: PII tool calls are captured by BrainAutoTracer via LangChain callbacks.
    We do NOT record them in _steps to avoid duplicate Graph Journey entries.
    """

    def __init__(
        self,
        sub_steps: list[dict[str, object]],
        session_id: str,
        anonymize_tool: BaseTool | None,
        deanonymize_tool: BaseTool | None,
        config: RunnableConfig | None = None,
    ):
        self.sub_steps = sub_steps
        self.session_id = session_id
        self.anonymize_tool = anonymize_tool
        self.deanonymize_tool = deanonymize_tool
        self.config = config

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass

    # ── hide: separate methods per data type ────────────────────────

    async def hide_messages(self, messages: list[BaseMessage]) -> list[BaseMessage]:
        """Anonymize a list of messages. Only HumanMessage content is masked."""
        if not self.anonymize_tool or not self.session_id:
            return messages

        res: list[BaseMessage] = []
        for item in messages:
            if isinstance(item, HumanMessage) and isinstance(item.content, str):
                masked = await pii_anonymize(
                    item.content,
                    tool=self.anonymize_tool,
                    session_id=self.session_id,
                    config=self.config,
                )
                res.append(HumanMessage(content=masked))
            else:
                res.append(item)
        return res

    async def hide_dict(self, data: dict[str, object]) -> dict[str, object]:
        """Anonymize a dict via JSON round-trip (single Zero API call)."""
        if not self.anonymize_tool or not self.session_id:
            return data

        import json

        try:
            raw = json.dumps(data, ensure_ascii=False, default=str)
            masked = await pii_anonymize(
                raw,
                tool=self.anonymize_tool,
                session_id=self.session_id,
                config=self.config,
            )
            result = json.loads(masked)
            if isinstance(result, dict):
                return result
            return data
        except (json.JSONDecodeError, TypeError):
            logger.warning("hide_dict: JSON round-trip failed, returning original")
            return data

    async def hide_text(self, text: str) -> str:
        """Anonymize a single string."""
        if not self.anonymize_tool or not self.session_id:
            return text
        return await pii_anonymize(
            text,
            tool=self.anonymize_tool,
            session_id=self.session_id,
            config=self.config,
        )

    # ── reveal: separate methods per data type ─────────────────────

    async def reveal_dict(self, data: dict[str, object]) -> dict[str, object]:
        """Deanonymize PII tokens in a dict via JSON round-trip."""
        if not self.deanonymize_tool or not self.session_id:
            return data

        import json

        try:
            raw = json.dumps(data, ensure_ascii=False, default=str)
            restored = await pii_deanonymize(
                raw,
                tool=self.deanonymize_tool,
                session_id=self.session_id,
                config=self.config,
            )
            result = json.loads(restored)
            if isinstance(result, dict):
                return result
            return data
        except (json.JSONDecodeError, TypeError):
            logger.warning("reveal_dict: JSON round-trip parse error, returning original")
            return data
        except PlatformServiceError:
            logger.warning("reveal_dict: deanonymize unavailable, returning original")
            return data

    async def reveal_text(self, text: str) -> str:
        """Deanonymize PII tokens in a string."""
        if not self.deanonymize_tool or not self.session_id:
            return text
        try:
            return await pii_deanonymize(
                text,
                tool=self.deanonymize_tool,
                session_id=self.session_id,
                config=self.config,
            )
        except PlatformServiceError:
            logger.warning("reveal_text: deanonymize unavailable, returning original")
            return text


__all__ = ["pii_anonymize", "pii_deanonymize", "PiiSession"]
