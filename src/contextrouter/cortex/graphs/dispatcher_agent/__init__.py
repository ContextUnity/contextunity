"""Dispatcher Agent Graph - Always-active agent with all tools connected.

This graph provides a persistent agent that:
- Automatically discovers and connects all available tools
- Runs continuously in the background
- Can be accessed via API or Python import
- Routes requests to appropriate tools based on context
"""

from __future__ import annotations

from .builder import build_dispatcher_graph, compile_dispatcher_graph

__all__ = ["build_dispatcher_graph", "compile_dispatcher_graph"]
