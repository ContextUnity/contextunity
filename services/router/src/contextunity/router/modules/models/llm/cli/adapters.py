"""Thin ``BaseLLM`` adapters: each CLI contributes its argv and its event decoder."""

from __future__ import annotations

import re
import tempfile
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, override

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.narrowing import as_int, as_str
from contextunity.core.types import is_object_dict

from contextunity.router.core import RouterConfig
from contextunity.router.core.config.models import CliSubscriptionProvider

from ...base import BaseLLM
from ...types import (
    BillingMode,
    FinalTextEvent,
    ModelCapabilityError,
    ModelError,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
    TextDeltaEvent,
    TextPart,
    UsageEvent,
    UsageStats,
)
from .transport import classify_cli_failure, require_operator_local, stream_cli_json

# A leading alphanumeric keeps a model name from being read as a CLI flag.
_MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*")


@dataclass(frozen=True, slots=True)
class CliEvent:
    """What one provider event contributes to the normalized stream.

    ``usage`` marks a successful turn end, ``failure`` a fatal one. ``notice``
    is non-fatal error text that explains a turn which never completes.
    """

    delta: str = ""
    final: str = ""
    usage: tuple[int, int] | None = None
    failure: str = ""
    notice: str = ""


def _event_dict(value: object) -> dict[str, object]:
    return value if is_object_dict(value) else {}


def _usage(raw: object, *extra_input: str) -> tuple[int, int] | None:
    usage = _event_dict(raw)
    if "input_tokens" not in usage or "output_tokens" not in usage:
        return None
    return sum(as_int(usage.get(key)) for key in ("input_tokens", *extra_input)), as_int(
        usage["output_tokens"]
    )


class _CliLLM(BaseLLM, ABC):
    """Stream one operator-subscription CLI turn as canonical model events."""

    billing_mode: ClassVar[BillingMode] = "subscription"
    cli: ClassVar[CliSubscriptionProvider]

    def __init__(self, config: RouterConfig, *, model_name: str, **_kwargs: object) -> None:
        """Admit the transport before any adapter exists."""
        require_operator_local(config, self.cli)
        if not _MODEL_NAME.fullmatch(model_name):
            raise ConfigurationError("CLI subscription model name is invalid")
        super().__init__(provider=f"{self.cli}-cli", model_name=model_name)
        self._config = config

    @abstractmethod
    def _argv(self, workdir: Path) -> list[str]:
        """Return a tool-free, non-persisting invocation that reads stdin."""

    @abstractmethod
    def _decode(self, event: dict[str, object]) -> CliEvent:
        """Normalize one provider event."""

    @override
    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        require_operator_local(self._config, self.cli)
        texts = [request.system or ""]
        for part in request.parts:
            if not isinstance(part, TextPart):
                raise ModelCapabilityError(
                    "CLI subscriptions accept text only", provider_info=self.provider_info
                )
            texts.append(part.text)
        text = ""
        notices: list[str] = []
        usage: tuple[int, int] | None = None
        # An empty working directory keeps project instructions and files out of reach.
        with tempfile.TemporaryDirectory(prefix="cu-cli-") as workdir:
            events = stream_cli_json(
                self._argv(Path(workdir)),
                "\n\n".join(filter(None, texts)),
                cwd=workdir,
                timeout_sec=request.timeout_sec
                or self._config.models.cli_subscriptions.timeout_sec,
                provider_info=self.provider_info,
                notices=notices,
            )
            try:
                async for raw in events:
                    event = self._decode(raw)
                    if event.failure:
                        raise classify_cli_failure(event.failure, self.provider_info)
                    if event.notice:
                        notices.append(event.notice)
                    if event.delta:
                        text += event.delta
                        yield TextDeltaEvent(delta=event.delta)
                    text = event.final or text
                    usage = event.usage or usage
            finally:
                await events.aclose()
        if usage is None:
            raise classify_cli_failure(" ".join(notices), self.provider_info)
        yield FinalTextEvent(text=text)
        yield UsageEvent(
            usage=UsageStats(
                input_tokens=usage[0],
                output_tokens=usage[1],
                total_tokens=sum(usage),
                billing_mode="subscription",
            )
        )

    @override
    async def _generate(self, request: ModelRequest) -> ModelResponse:
        stream = self.stream(request)
        async for _event in stream:
            pass
        response = stream.response
        if response is None:
            raise ModelError(
                "CLI subscription stream did not complete", provider_info=self.provider_info
            )
        return response


class ClaudeCliLLM(_CliLLM):
    """``claude -p`` with stream-json output."""

    cli: ClassVar[CliSubscriptionProvider] = "claude"

    @override
    def _argv(self, workdir: Path) -> list[str]:
        flags = "claude -p --output-format stream-json --verbose --include-partial-messages"
        isolation = "--strict-mcp-config --no-session-persistence --disable-slash-commands"
        return [
            *flags.split(),
            *isolation.split(),
            "--tools",
            "",
            "--setting-sources",
            "",
            "--model",
            self._model_name,
        ]

    @override
    def _decode(self, event: dict[str, object]) -> CliEvent:
        if event.get("type") == "stream_event":
            delta = _event_dict(_event_dict(event.get("event")).get("delta"))
            return CliEvent(
                delta=as_str(delta.get("text")) if delta.get("type") == "text_delta" else ""
            )
        if event.get("type") != "result":
            return CliEvent()
        result = as_str(event.get("result"))
        if event.get("is_error") or event.get("subtype") != "success":
            return CliEvent(
                failure=f"{event.get('subtype')} {event.get('api_error_status')} {result}"
            )
        usage = _usage(event.get("usage"), "cache_creation_input_tokens", "cache_read_input_tokens")
        return CliEvent(final=result, usage=usage)


class CodexCliLLM(_CliLLM):
    """``codex exec`` with JSONL output."""

    cli: ClassVar[CliSubscriptionProvider] = "codex"

    @override
    def _argv(self, workdir: Path) -> list[str]:
        flags = "codex exec --json --sandbox read-only --skip-git-repo-check --ephemeral --ignore-user-config"
        isolation = "--ignore-rules --web-search disabled --no-subagents"
        disabled = "shell_tool unified_exec plugins hooks computer_use browser_use in_app_browser image_generation"
        toggles = [item for feature in disabled.split() for item in ("--disable", feature)]
        return [*flags.split(), *isolation.split(), *toggles, "--model", self._model_name, "-"]

    @override
    def _decode(self, event: dict[str, object]) -> CliEvent:
        match event.get("type"):
            case "item.completed":
                item = _event_dict(event.get("item"))
                return CliEvent(
                    delta=as_str(item.get("text")) if item.get("type") == "agent_message" else ""
                )
            case "turn.completed":
                return CliEvent(usage=_usage(event.get("usage")))
            case "turn.failed":
                return CliEvent(
                    failure=as_str(_event_dict(event.get("error")).get("message")) or "turn failed"
                )
            case "error":
                # Codex also reports recoverable reconnects with this type.
                return CliEvent(notice=as_str(event.get("message")))
            case _:
                return CliEvent()


class GeminiCliLLM(_CliLLM):
    """``gemini`` headless mode with stream-json output."""

    cli: ClassVar[CliSubscriptionProvider] = "gemini"

    @override
    def _argv(self, workdir: Path) -> list[str]:
        policy = workdir / "deny-tools.toml"
        _ = policy.write_text('[[rule]]\ntoolName = "*"\ndecision = "deny"\npriority = 999\n')
        flags = "gemini --output-format stream-json --approval-mode plan --extensions none"
        return [*flags.split(), "--admin-policy", str(policy), "--model", self._model_name]

    @override
    def _decode(self, event: dict[str, object]) -> CliEvent:
        match event.get("type"):
            case "message" if event.get("role") == "assistant":
                return CliEvent(delta=as_str(event.get("content")))
            case "error":
                return CliEvent(notice=as_str(event.get("message")))
            case "result" if event.get("status") == "success":
                return CliEvent(usage=_usage(event.get("stats")))
            case "result":
                error = _event_dict(event.get("error"))
                return CliEvent(failure=f"{error.get('type')} {error.get('message')}")
            case _:
                return CliEvent()
