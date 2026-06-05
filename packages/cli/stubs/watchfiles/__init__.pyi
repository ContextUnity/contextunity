from collections.abc import AsyncIterator
from pathlib import Path

from watchfiles.main import Change

def awatch(
    *paths: Path | str,
    debounce: int = ...,
    step: int = ...,
    recursive: bool = ...,
) -> AsyncIterator[set[tuple[Change, str]]]: ...
