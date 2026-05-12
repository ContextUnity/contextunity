"""Typed bridges between generic platform state and domain-specific states."""

from __future__ import annotations

from typing import cast

from langchain_core.runnables.config import RunnableConfig

EMPTY_RUNNABLE_CONFIG = cast(RunnableConfig, cast(object, {}))


__all__ = ["EMPTY_RUNNABLE_CONFIG"]
