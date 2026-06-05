from collections.abc import Callable, Sequence
from typing import TypeVar

_F = TypeVar("_F", bound=Callable[..., object])

def api_view(http_method_names: Sequence[str] | None = None) -> Callable[[_F], _F]: ...
