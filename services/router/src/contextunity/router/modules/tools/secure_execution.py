"""Final execution for composed SecureTool wrappers."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import TYPE_CHECKING

from langchain_core.callbacks import CallbackManagerForToolRun
from langchain_core.runnables.config import RunnableConfig

from contextunity.router.core.context import reset_current_access_token
from contextunity.router.langchain_boundaries import tool_arun_method, tool_run_method
from contextunity.router.modules.tools.secure_context import prepare_execution

if TYPE_CHECKING:
    from contextunity.router.modules.tools.secure import SecureTool


def _call(
    implementation: Callable[..., object],
    args: tuple[object, ...],
    kwargs: dict[str, object],
    run_manager: CallbackManagerForToolRun | None,
    config: RunnableConfig | None,
) -> object:
    parameters = inspect.signature(implementation).parameters
    accepts_kwargs = any(
        parameter.kind == parameter.VAR_KEYWORD for parameter in parameters.values()
    )
    if "run_manager" in parameters or accepts_kwargs:
        kwargs["run_manager"] = run_manager
    if "config" in parameters or accepts_kwargs:
        kwargs["config"] = config
    return implementation(*args, **kwargs)


def execute_sync(
    tool: SecureTool,
    args: tuple[object, ...],
    run_manager: CallbackManagerForToolRun | None,
    config: RunnableConfig | None,
    kwargs: dict[str, object],
) -> object:
    secure_kwargs, token_ref = prepare_execution(tool, dict(kwargs))
    try:
        wrapped_tool = tool.wrapped_tool
        if wrapped_tool is None:
            raise NotImplementedError(f"SecureTool '{tool.name}' has no wrapped BaseTool")
        return _call(tool_run_method(wrapped_tool), args, secure_kwargs, run_manager, config)
    finally:
        if token_ref is not None:
            reset_current_access_token(token_ref)


async def execute_async(
    tool: SecureTool,
    args: tuple[object, ...],
    run_manager: CallbackManagerForToolRun | None,
    config: RunnableConfig | None,
    kwargs: dict[str, object],
) -> object:
    secure_kwargs, token_ref = prepare_execution(tool, dict(kwargs))
    try:
        wrapped_tool = tool.wrapped_tool
        if wrapped_tool is None:
            raise NotImplementedError(f"SecureTool '{tool.name}' has no wrapped BaseTool")
        result = _call(tool_arun_method(wrapped_tool), args, secure_kwargs, run_manager, config)
        return await result if inspect.isawaitable(result) else result
    finally:
        if token_ref is not None:
            reset_current_access_token(token_ref)
