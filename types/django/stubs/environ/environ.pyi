from collections.abc import Callable, Mapping
from os import PathLike
from pathlib import Path
from typing import TypeVar, overload
from urllib.parse import ParseResult

_CastT = TypeVar("_CastT")

DEFAULT_DATABASE_ENV: str

class NoValue:
    def __repr__(self) -> str: ...

NOTSET: NoValue

class Env:
    NOTSET: NoValue
    ENVIRON: Mapping[str, str]
    DEFAULT_DATABASE_ENV: str

    def __init__(
        self,
        **scheme: tuple[type[object], object] | tuple[type[object], list[object]] | object,
    ) -> None: ...
    @classmethod
    def read_env(
        cls,
        env_file: str | PathLike[str] | Path | None = None,
        overwrite: bool = False,
        parse_comments: bool = False,
        encoding: str = "utf8",
        **overrides: str,
    ) -> None: ...
    def __call__(
        self,
        var: str,
        cast: Callable[[str], object] | type[object] | None = None,
        default: object = ...,
        parse_default: bool = False,
    ) -> object: ...
    def __contains__(self, var: str) -> bool: ...
    def str(
        self,
        var: str,
        default: str | NoValue = ...,
        multiline: bool = False,
        choices: NoValue | tuple[str, ...] = ...,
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
    def list(self, var: str, cast: None = None, default: NoValue = ...) -> list[str]: ...
    @overload
    def list(
        self,
        var: str,
        cast: Callable[[str], _CastT],
        default: list[_CastT] | NoValue = ...,
    ) -> list[_CastT]: ...
    @overload
    def list(
        self,
        var: str,
        cast: type[_CastT],
        default: list[_CastT] | NoValue = ...,
    ) -> list[_CastT]: ...
    def tuple(
        self,
        var: str,
        cast: Callable[[str], object] | type[object] | None = None,
        default: tuple[object, ...] | NoValue = ...,
    ) -> tuple[object, ...]: ...
    def dict(
        self,
        var: str,
        cast: type[dict[str, object]] = ...,
        default: dict[str, object] | NoValue = ...,
    ) -> dict[str, object]: ...
    def url(self, var: str, default: NoValue = ...) -> ParseResult: ...
    def db_url(
        self,
        var: str = ...,
        default: NoValue = ...,
        engine: str | None = None,
    ) -> dict[str, object]: ...

    db: Callable[..., dict[str, object]]

    def cache_url(
        self,
        var: str = ...,
        default: NoValue = ...,
        backend: str | None = None,
    ) -> dict[str, object]: ...

    cache: Callable[..., dict[str, object]]

    def email_url(
        self,
        var: str = ...,
        default: NoValue = ...,
        backend: str | None = None,
    ) -> dict[str, object]: ...

    email: Callable[..., dict[str, object]]

    @classmethod
    def db_url_config(cls, url: str, engine: str | None = None) -> dict[str, object]: ...
