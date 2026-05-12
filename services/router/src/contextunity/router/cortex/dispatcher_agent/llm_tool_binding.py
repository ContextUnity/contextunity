"""Protocol bridge: router ``BaseModel`` LLMs expose LangChain ``bind_tools`` / ``ainvoke``."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from langchain_core.tools import BaseTool


class RunnableToolBinding(Protocol):
    """Return type of ``bind_tools`` — LangChain runnable with async invoke."""

    async def ainvoke(self, input: object, /, **kwargs: object) -> object: ...


class LLMWithToolBind(Protocol):
    """LLM surface used by dispatcher ``agent_node`` (implemented by LangChain-backed providers)."""

    def bind_tools(self, tools: Sequence[BaseTool], /) -> RunnableToolBinding: ...


__all__ = ["LLMWithToolBind", "RunnableToolBinding"]
