"""Async helper — run BrainDataClient coroutines from sync Django views."""

import asyncio
from typing import Any, Callable, TypeVar

from contextunity.core import get_contextunit_logger

logger = get_contextunit_logger(__name__)

T = TypeVar("T")


def run_brain_async(coro_factory: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Run an async BrainDataClient call from a sync Django view.

    Creates a new event loop, runs the coroutine, and cleans up.
    Returns the result or a fallback value on error.

    Usage:
        traces = run_brain_async(client.get_traces, tenant_id="default", limit=50)
    """
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(coro_factory(*args, **kwargs))
    except Exception as e:
        logger.warning("Brain async call failed: %s", e)
        return None
    finally:
        asyncio.set_event_loop(None)
        loop.close()
