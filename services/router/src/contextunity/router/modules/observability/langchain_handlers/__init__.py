"""LangChain callback handler mixin for BrainAutoTracer.

Handles standard LangChain lifecycle events:
  - Chain start/end
  - Tool start/end
  - ChatModel start/end
  - LLM end (shared logic with ChatModel)
"""

from __future__ import annotations

from .chain import ChainCallbackMixin, propagate_chain_tokens_to_assistants
from .model import ModelCallbackMixin
from .tool import ToolCallbackMixin


class LangchainCallbackMixin(
    ChainCallbackMixin,
    ToolCallbackMixin,
    ModelCallbackMixin,
):
    """Mixin providing standard LangChain AsyncCallbackHandler methods.

    Requires the host class to provide:
      - ``self.root_spans``: list of top-level spans
      - ``self.spans``: dict mapping run_id → span
      - ``self.last_token_usage``: dict for cumulative token tracking
      - ``self.get_active_parent_list(parent_run_id)``: method
    """


__all__ = ["LangchainCallbackMixin", "propagate_chain_tokens_to_assistants"]
