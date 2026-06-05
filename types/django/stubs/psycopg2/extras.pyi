from collections.abc import Iterable, Sequence

def execute_values(
    cur: object,
    sql: str,
    argslist: Iterable[Sequence[object]],
    template: str | None = None,
    page_size: int = 100,
    fetch: bool = False,
) -> None: ...
