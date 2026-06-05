from collections.abc import Callable
from datetime import datetime

class Huey:
    def task(self, *args: object, **kwargs: object) -> Callable[..., object]: ...

class RedisHuey(Huey):
    def __init__(self, name: str, *, url: str | None = ..., **kwargs: object) -> None: ...

class SqliteHuey(Huey):
    def __init__(self, name: str, *, filename: str | None = ..., **kwargs: object) -> None: ...

def crontab(
    *,
    month: int | None = ...,
    day: int | None = ...,
    hour: int = ...,
    minute: int = ...,
    day_of_week: int | None = ...,
) -> Callable[[datetime], bool]: ...
