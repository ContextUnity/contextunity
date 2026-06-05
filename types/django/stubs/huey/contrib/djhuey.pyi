from collections.abc import Callable
from typing import ParamSpec, TypeVar

_P = ParamSpec("_P")
_R = TypeVar("_R")

class DbTaskWrapper[**P, R]:
    def __call__(self, *args: P.args, **kwargs: P.kwargs) -> object: ...
    def call_local(self, *args: P.args, **kwargs: P.kwargs) -> R: ...

class HueyInstance:
    def result(self, task_id: str) -> object: ...

HUEY: HueyInstance

def db_task(
    retries: int = ...,
    retry_delay: int = ...,
    context: bool = ...,
    name: str | None = ...,
    **kwargs: object,
) -> Callable[[Callable[_P, _R]], DbTaskWrapper[_P, _R]]: ...
def db_periodic_task(
    validate_datetime: Callable[..., bool],
    retries: int = ...,
    retry_delay: int = ...,
    context: bool = ...,
    name: str | None = ...,
    **kwargs: object,
) -> Callable[[Callable[_P, _R]], DbTaskWrapper[_P, _R]]: ...
def lock_task(lock_name: str) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]: ...
