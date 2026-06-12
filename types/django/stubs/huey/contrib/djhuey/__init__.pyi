from collections.abc import Callable
from typing import ParamSpec, TypeVar

_P = ParamSpec("_P")
_R = TypeVar("_R")

class HueyInstance:
    def result(self, task_id: str) -> object: ...

class TaskWrapper[**P, R]:
    def __call__(self, *args: P.args, **kwargs: P.kwargs) -> object: ...
    def call_local(self, *args: P.args, **kwargs: P.kwargs) -> R: ...
    def schedule(
        self,
        args: object | None = None,
        kwargs: dict[str, object] | None = None,
        *,
        eta: object | None = None,
        delay: int | float | None = None,
        priority: int | None = None,
        retries: int | None = None,
        retry_delay: int | None = None,
        expires: object | None = None,
        id: str | None = None,
    ) -> object: ...

HUEY: HueyInstance

def task(
    retries: int = ...,
    retry_delay: int = ...,
    context: bool = ...,
    name: str | None = ...,
    **kwargs: object,
) -> Callable[[Callable[_P, _R]], TaskWrapper[_P, _R]]: ...
def periodic_task(
    validate_datetime: Callable[..., bool],
    retries: int = ...,
    retry_delay: int = ...,
    context: bool = ...,
    name: str | None = ...,
    **kwargs: object,
) -> Callable[[Callable[_P, _R]], TaskWrapper[_P, _R]]: ...
def db_task(
    retries: int = ...,
    retry_delay: int = ...,
    context: bool = ...,
    name: str | None = ...,
    **kwargs: object,
) -> Callable[[Callable[_P, _R]], TaskWrapper[_P, _R]]: ...
def db_periodic_task(
    validate_datetime: Callable[..., bool],
    retries: int = ...,
    retry_delay: int = ...,
    context: bool = ...,
    name: str | None = ...,
    **kwargs: object,
) -> Callable[[Callable[_P, _R]], TaskWrapper[_P, _R]]: ...
def lock_task(lock_name: str) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]: ...
