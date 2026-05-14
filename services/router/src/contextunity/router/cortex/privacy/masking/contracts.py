"""Runtime-checked contracts for optional masking dependencies."""

from __future__ import annotations

import importlib
from collections.abc import Collection, Iterable, Iterator
from typing import Any, Literal, Mapping, Protocol, TypeAlias, cast


class _IlocIndexerLike(Protocol):
    def __getitem__(self, key: int) -> Any: ...


class PandasSeriesLike(Protocol):
    """Minimal pandas Series surface used by masking/scanning."""

    @property
    def values(self) -> Collection[Any]: ...

    @property
    def iloc(self) -> _IlocIndexerLike: ...

    def items(self) -> Iterable[tuple[Any, Any]]: ...

    def apply(self, func: Any) -> "PandasSeriesLike": ...

    def __iter__(self) -> Iterator[Any]: ...


class _AtIndexerLike(Protocol):
    """Minimal pandas .at indexer surface used by masking."""

    def __setitem__(self, key: tuple[Any, str], value: Any) -> None: ...


class PandasFrameLike(Protocol):
    """Minimal pandas DataFrame surface used by masking/scanning."""

    columns: Collection[str]
    at: _AtIndexerLike

    def copy(self) -> "PandasFrameLike": ...

    def drop(self, *, columns: list[str]) -> "PandasFrameLike": ...

    def __getitem__(self, key: str) -> PandasSeriesLike: ...

    def __setitem__(self, key: str, value: Any) -> None: ...

    def select_dtypes(self, *, include: list[str]) -> "PandasFrameLike": ...

    def __len__(self) -> int: ...


class PresidioResultLike(Protocol):
    """Minimal presidio analyzer result shape."""

    entity_type: str


class PresidioAnalyzerLike(Protocol):
    """Minimal analyzer surface used by scanner."""

    def analyze(self, text: str, *, language: str) -> list[PresidioResultLike]: ...


MaskingOperation = Literal["mask", "unmask", "scan", "destroy"]
MaskingEntityCounts: TypeAlias = dict[str, int]
MaskingAuditMetadata: TypeAlias = Mapping[str, object]


def as_pandas_frame(df: object) -> PandasFrameLike:
    """Validate and cast object to dataframe-like protocol."""
    pandas_mod = importlib.import_module("pandas")
    dataframe_cls = getattr(pandas_mod, "DataFrame")
    if not isinstance(df, dataframe_cls):
        raise TypeError(f"Expected DataFrame, got {type(df)}")
    return cast(PandasFrameLike, df)


def load_presidio_analyzer() -> PresidioAnalyzerLike:
    """Load AnalyzerEngine from presidio-analyzer package."""
    presidio_mod = importlib.import_module("presidio_analyzer")
    analyzer_cls = getattr(presidio_mod, "AnalyzerEngine")
    analyzer = analyzer_cls()
    return cast(PresidioAnalyzerLike, analyzer)
