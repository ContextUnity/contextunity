from os import PathLike
from typing import ClassVar, TypeVar, overload
from urllib.parse import ParseResult

_T = TypeVar("_T")
_StrPath = str | PathLike[str]

class NoValue:
    def __repr__(self) -> str: ...

class Env:
    NOTSET: ClassVar[NoValue]
    DEFAULT_DATABASE_ENV: ClassVar[str]

    ENVIRON: dict[str, str]

    def __init__(self, **scheme: tuple[type[object], object]) -> None: ...
    def __call__(
        self,
        var: str,
        cast: type[_T] | None = None,
        default: _T | NoValue = ...,
        parse_default: bool = False,
    ) -> _T: ...
    def __contains__(self, var: str) -> bool: ...
    def str(
        self,
        var: str,
        default: str | NoValue = ...,
        multiline: bool = False,
        choices: NoValue = ...,
    ) -> str: ...
    def bytes(
        self,
        var: str,
        default: bytes | NoValue = ...,
        encoding: str = "utf8",
    ) -> bytes: ...
    def bool(self, var: str, default: bool | NoValue = ...) -> bool: ...
    def int(self, var: str, default: int | NoValue = ...) -> int: ...
    def float(self, var: str, default: float | NoValue = ...) -> float: ...
    def json(self, var: str, default: object = ...) -> object: ...
    @overload
    def list(
        self,
        var: str,
        cast: None = None,
        default: list[str] | NoValue = ...,
    ) -> list[str]: ...
    @overload
    def list(
        self,
        var: str,
        cast: type[_T],
        default: list[_T] | NoValue = ...,
    ) -> list[_T]: ...
    def tuple(
        self,
        var: str,
        cast: type[_T] | None = None,
        default: tuple[_T, ...] | NoValue = ...,
    ) -> tuple[_T, ...]: ...
    def dict(
        self,
        var: str,
        cast: type[dict[str, object]] = dict,
        default: dict[str, object] | NoValue = ...,
    ) -> dict[str, object]: ...
    def url(self, var: str, default: NoValue = ...) -> ParseResult: ...
    def db_url(
        self,
        var: str = ...,
        default: NoValue = ...,
        engine: str | None = None,
    ) -> dict[str, object]: ...
    db = db_url
    @classmethod
    def read_env(
        cls,
        env_file: _StrPath | None = None,
        overwrite: bool = False,
        parse_comments: bool = False,
        encoding: str = "utf8",
        **overrides: str,
    ) -> None: ...

__all__ = ["Env", "NoValue"]
