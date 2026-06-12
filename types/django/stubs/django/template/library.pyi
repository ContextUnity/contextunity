from collections.abc import Callable
from typing import TypeVar, overload

_F = TypeVar("_F", bound=Callable[..., object])

class Library:
    def __init__(self) -> None: ...
    @overload
    def filter(
        self,
        name: _F,
        filter_func: None = None,
        *,
        is_safe: bool = False,
        needs_autoescape: bool = False,
        expects_localtime: bool = False,
    ) -> _F: ...
    @overload
    def filter(
        self,
        name: str | None,
        filter_func: _F,
        *,
        is_safe: bool = False,
        needs_autoescape: bool = False,
        expects_localtime: bool = False,
    ) -> _F: ...
    @overload
    def filter(
        self,
        name: str | None = None,
        filter_func: None = None,
        *,
        is_safe: bool = False,
        needs_autoescape: bool = False,
        expects_localtime: bool = False,
    ) -> Callable[[_F], _F]: ...
    @overload
    def simple_tag(
        self,
        func: _F,
        *,
        takes_context: bool = False,
        name: str | None = None,
    ) -> _F: ...
    @overload
    def simple_tag(
        self,
        func: None = None,
        *,
        takes_context: bool = False,
        name: str | None = None,
    ) -> Callable[[_F], _F]: ...
