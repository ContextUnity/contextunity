"""PII helpers — anonymize/deanonymize text around LLM calls.

Infrastructure layer: calls cortex.privacy.Anonymizer directly (in-process).
No LangChain tools, no gRPC — direct function calls.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from contextunity.core import get_contextunit_logger
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

logger = get_contextunit_logger(__name__)

__all__ = ["PiiSession", "should_apply_prompt_pii"]

if TYPE_CHECKING:
    from contextunity.router.modules.models.types import ModelRequest

# Keys that contain non-serializable infrastructure objects (ContextToken, metadata)
# and must be excluded from PII processing.
_INFRA_KEYS: frozenset[str] = frozenset({"__token__", "metadata"})

# JSON-safe types for dict filtering (hide_dict split only).
_JSON_SAFE = (str, int, float, bool, list, dict, type(None))


def _user_roles(role: str) -> bool:
    r = role.strip().lower()
    return r in ("user", "human")


def should_apply_prompt_pii() -> bool:
    """Return true when the active node token can use Router privacy masking."""
    try:
        from contextunity.router.core.context import get_current_access_token

        token = get_current_access_token()
    except Exception:
        return False
    return bool(
        token
        and token.has_permission("privacy:anonymize")
        and token.has_permission("privacy:deanonymize")
    )


class PiiSession:
    """Infrastructure-level PII anonymization around LLM nodes.

    Calls cortex.privacy.Anonymizer directly — no LangChain tool indirection.
    Created per-node by secure_node.py when pii_masking=True.

    Note: PII operations are captured by BrainAutoTracer via callbacks.
    We do NOT record them in _steps to avoid duplicate Graph Journey entries.
    """

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        self._anonymizer = self._create_anonymizer(session_id)

    @staticmethod
    def _pii_encryption_ttl_seconds() -> int:
        try:
            from contextunity.router.core.config.main import get_core_config

            return int(get_core_config().privacy.pii_encryption_ttl_seconds)
        except Exception:
            return 60

    @staticmethod
    def _create_anonymizer(session_id: str):
        """Create an in-process Anonymizer with ephemeral AES-256 encryption.

        Each session gets its own MappingStore with a unique AES-256-GCM key
        generated from os.urandom (CSPRNG). Keys exist only in RAM and are
        destroyed when PiiSession.destroy() is called.
        """
        from contextunity.router.cortex.privacy.anonymizer import Anonymizer
        from contextunity.router.cortex.privacy.masking import MappingStore
        from contextunity.router.cortex.privacy.masking.defaults import DEFAULT_MASKING_CONFIG
        from contextunity.router.cortex.privacy.masking.encryption import (
            EphemeralAES256Backend,
            PlaintextBackend,
        )

        ttl = PiiSession._pii_encryption_ttl_seconds()
        try:
            encryption = EphemeralAES256Backend(key_ttl_seconds=ttl)
        except ImportError:
            logger.warning(
                "cryptography not installed — PII values stored without encryption. "
                "Install `cryptography` for AES-256-GCM protection."
            )
            encryption = PlaintextBackend()

        store = MappingStore(
            session_id=session_id,
            db_path=":memory:",
            encryption=encryption,
        )
        return Anonymizer(store=store, config=DEFAULT_MASKING_CONFIG)

    # ── hide: separate methods per data type ────────────────────────

    def hide_messages(self, messages: list[Any]) -> list[Any]:
        """Anonymize messages. Human / user string content is masked.

        Supports :class:`~langchain_core.messages.BaseMessage` and OpenAI-style
        ``{"role": "user", "content": "..."}`` dict items.
        """
        res: list[Any] = []
        for item in messages:
            if isinstance(item, HumanMessage) and isinstance(item.content, str):
                text = self._anonymizer.anonymize(item.content).text
                res.append(HumanMessage(content=text))
            elif isinstance(item, dict):
                role = str(item.get("role", "user"))
                content = item.get("content")
                if _user_roles(role) and isinstance(content, str):
                    masked = self._anonymizer.anonymize(content).text
                    new_item = dict(item)
                    new_item["content"] = masked
                    res.append(new_item)
                else:
                    res.append(item)
            else:
                res.append(item)
        return res

    def hide_dict(self, data: dict[str, object]) -> dict[str, object]:
        """Anonymize PII inside a dict, including nested JSON-like payloads.

        Infrastructure keys (__token__, metadata) and non-serializable
        values are preserved unchanged.
        """
        return {k: v if k in _INFRA_KEYS else self.hide_value(v) for k, v in data.items()}

    def hide_value(self, value: object) -> object:
        """Anonymize PII inside JSON-like values."""
        if isinstance(value, str):
            return self.hide_text(value)
        if isinstance(value, dict):
            return {
                str(k): v if str(k) in _INFRA_KEYS else self.hide_value(v) for k, v in value.items()
            }
        if isinstance(value, list):
            return [self.hide_value(v) for v in value]
        if isinstance(value, _JSON_SAFE):
            return value
        return value

    def hide_text(self, text: str) -> str:
        """Anonymize a single string."""
        return self._anonymizer.anonymize(text).text

    def hide_model_request(self, request: ModelRequest) -> ModelRequest:
        """Anonymize the exact ModelRequest before telemetry/provider call."""
        from contextunity.router.modules.models.types import TextPart

        update: dict[str, object] = {}
        if request.system:
            update["system"] = self.hide_text(request.system)

        parts = []
        for part in request.parts:
            if isinstance(part, TextPart):
                parts.append(part.model_copy(update={"text": self.hide_text(part.text)}))
            else:
                parts.append(part)
        update["parts"] = parts
        return request.model_copy(update=update)

    def hide_trace_messages(self, messages: list[BaseMessage]) -> list[BaseMessage]:
        """Anonymize display messages derived from the same prompt payload."""
        return [self._hide_message(msg) for msg in messages]

    def emit_tool_result(
        self,
        tool_name: str,
        result: dict[str, object],
        *,
        node_name: str | None = None,
    ) -> None:
        """Expose prompt-level privacy operations in Graph Journey."""
        try:
            from langchain_core.callbacks import dispatch_custom_event

            from contextunity.router.cortex.events import BrainEvent

            dispatch_custom_event(
                "brain_event",
                {
                    "event": BrainEvent(
                        type="tool_result",
                        node=node_name,
                        data={
                            "status": "ok",
                            "duration_ms": 0,
                            "tool_kind": "privacy",
                            "tool_binding": tool_name,
                            "handler": tool_name,
                            "source": "router_privacy",
                            "args": {"scope": "model_prompt"},
                            "result": result,
                            "error": None,
                        },
                    )
                },
            )
        except RuntimeError:
            pass

    def entities_masked_total(self) -> int:
        """Return total entities masked in this prompt privacy session."""
        return int(self._anonymizer.get_stats().get("entities_total", 0))

    # ── reveal: separate methods per data type ─────────────────────

    def reveal_dict(self, data: dict[str, object]) -> dict[str, object]:
        """Deanonymize PII tokens in a dict.

        Walks dict/list values without JSON round-tripping so LangChain
        :class:`~langchain_core.messages.BaseMessage` instances stay typed.

        Infrastructure keys (__token__, metadata) are preserved unchanged.
        """
        out: dict[str, object] = {}
        for k, v in data.items():
            if k in _INFRA_KEYS:
                out[k] = v
            else:
                out[k] = self._reveal_value(v)
        return out

    def _reveal_value(self, value: object) -> object:
        if isinstance(value, str):
            return self._anonymizer.deanonymize(value)
        if isinstance(value, BaseMessage):
            return self._reveal_message(value)
        if isinstance(value, dict):
            return {ik: self._reveal_value(iv) for ik, iv in value.items()}
        if isinstance(value, list):
            return [self._reveal_value(iv) for iv in value]
        return value

    def _reveal_message(self, msg: BaseMessage) -> BaseMessage:
        content = getattr(msg, "content", None)
        if not isinstance(content, str):
            return msg
        revealed = self._anonymizer.deanonymize(content)
        model_copy = getattr(msg, "model_copy", None)
        if callable(model_copy):
            return model_copy(update={"content": revealed})
        # Fallback for non-Pydantic message implementations
        if isinstance(msg, HumanMessage):
            return HumanMessage(content=revealed)
        if isinstance(msg, AIMessage):
            return AIMessage(content=revealed)
        return msg

    def _hide_message(self, msg: BaseMessage) -> BaseMessage:
        content = getattr(msg, "content", None)
        if not isinstance(content, str):
            return msg
        masked = self.hide_text(content)
        model_copy = getattr(msg, "model_copy", None)
        if callable(model_copy):
            return model_copy(update={"content": masked})
        if isinstance(msg, HumanMessage):
            return HumanMessage(content=masked)
        if isinstance(msg, AIMessage):
            return AIMessage(content=masked)
        return msg

    def reveal_text(self, text: str) -> str:
        """Deanonymize PII tokens in a string."""
        return self._anonymizer.deanonymize(text)

    def destroy(self) -> None:
        """Destroy session — wipe PII mappings AND ephemeral encryption keys from RAM.

        After this call, no PII values from this session can be recovered.
        """
        self._anonymizer.reset()
        # Wipe ephemeral AES-256 keys if the backend supports it
        store = self._anonymizer._store
        if hasattr(store._enc, "destroy_all_keys"):
            store._enc.destroy_all_keys()
