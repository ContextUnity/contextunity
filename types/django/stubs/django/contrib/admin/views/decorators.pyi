from collections.abc import Callable
from typing import TypeVar, overload

from django.utils.functional import _StrPromise

_C = TypeVar("_C", bound=Callable[..., object])

@overload
def staff_member_required(
    view_func: _C,
    redirect_field_name: str | None = ...,
    login_url: str | _StrPromise = ...,
) -> _C: ...
@overload
def staff_member_required(
    view_func: None = None,
    redirect_field_name: str | None = ...,
    login_url: str | _StrPromise = ...,
) -> Callable[[_C], _C]: ...
