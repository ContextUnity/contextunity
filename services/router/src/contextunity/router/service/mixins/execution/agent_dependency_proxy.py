"""Typed late-bound callable used to preserve the ``execution.agent`` facade."""

from __future__ import annotations

from collections.abc import Callable


class FacadeCallable[**Params, Result]:
    """Resolve a facade callable for every invocation, including monkeypatches."""

    def __init__(self, resolver: Callable[[], Callable[Params, Result]]) -> None:
        self._resolver = resolver

    def __call__(self, *args: Params.args, **kwargs: Params.kwargs) -> Result:
        return self._resolver()(*args, **kwargs)


__all__ = ["FacadeCallable"]
