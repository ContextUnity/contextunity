"""Read-only SQL guard and bounded SQL result serialization contracts."""

from __future__ import annotations

from collections.abc import Callable, Sequence

import pytest
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.types import is_object_dict, is_object_list
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables.config import RunnableConfig

from contextunity.router.cortex.compiler.platform_tools.helpers.sql import (
    DEFAULT_MAX_SQL_LENGTH,
    TokenUsageDict,
    build_data_context,
    validate_sql_syntax,
)
from contextunity.router.cortex.compiler.platform_tools.sql_visualizer import make_visualizer_node
from contextunity.router.cortex.types import GraphState, StateUpdate
from contextunity.router.modules.models import model_registry

from .node_executor_test_support import make_state

_KEYWORDS = (
    "DROP",
    "TRUNCATE",
    "ALTER",
    "INSERT",
    "UPDATE",
    "DELETE",
    "CREATE",
    "GRANT",
    "REVOKE",
)


@pytest.mark.parametrize("keyword", _KEYWORDS)
@pytest.mark.parametrize("spelling", [str.upper, str.lower, str.title])
def test_rejects_each_mutating_keyword(keyword: str, spelling: Callable[[str], str]) -> None:
    error = validate_sql_syntax(f"SELECT 1; {spelling(keyword)} x")
    assert error is not None
    assert f"forbidden keyword {keyword}" in error


@pytest.mark.parametrize(
    ("sql", "fragment"),
    [
        pytest.param("WITH x AS (DELETE FROM t RETURNING *) SELECT * FROM x", "DELETE", id="cte"),
        pytest.param("SELECT 1; /* x */ DROP TABLE t", "DROP", id="after-comment"),
        pytest.param("SELECT 1; DROP/**/TABLE t", "DROP", id="comment-as-space"),
        pytest.param("SELECT '--'; DROP TABLE t", "DROP", id="dashes-in-literal"),
        pytest.param("SELECT 1 -- '\n; DROP TABLE t; SELECT '1'", "DROP", id="quote-in-comment"),
        pytest.param("SELECT $$'$$; DROP TABLE t; SELECT '1'", "DROP", id="dollar-quote"),
        pytest.param("SELECT $a$'$a$; DROP TABLE t; SELECT '1'", "DROP", id="tagged-dollar"),
        pytest.param("SELECT E'\\''; DROP TABLE t; --'", "DROP", id="e-string-escape"),
        pytest.param("SELECT 'a\\'; DROP TABLE t; --'", "DROP", id="standard-backslash"),
        pytest.param("SELECT 'a\\''; DROP TABLE t; --'", "DROP", id="escaped-backslash"),
        pytest.param("SELECT E'\\'', 'a\\'; DROP TABLE t; --'", "DROP", id="mixed-e-and-standard"),
        pytest.param("SELECT * FROM (SELECT ')' FROM t", "Unbalanced", id="unbalanced"),
        pytest.param("SELECT 1 /* /* */ ' */; DROP TABLE t; --'", "nested", id="nested-comment"),
        pytest.param("SELECT 1 /*! DROP TABLE t */", "executable", id="executable-comment"),
        pytest.param("", "empty", id="empty"),
        pytest.param(" \n\t", "empty", id="whitespace"),
        pytest.param("SELECT 1 WHERE a IN (/* x */)", "empty IN()", id="comment-only-in"),
    ],
)
def test_rejects_evasive_or_malformed_sql(sql: str, fragment: str) -> None:
    error = validate_sql_syntax(sql)
    assert error is not None
    assert fragment in error


@pytest.mark.parametrize(
    "sql",
    [
        pytest.param(
            "SELECT deleted_at, created_at, updated_by, grant_id, drop_rate, insert_count FROM t",
            id="keyword-substrings",
        ),
        pytest.param("SELECT backdrop, my_update, pre_drop FROM t", id="keyword-suffixes"),
        pytest.param("WITH c AS (SELECT 1 AS n) SELECT n FROM c", id="cte"),
        pytest.param(
            "WITH batch$update AS (SELECT 7 AS val) SELECT val FROM batch$update",
            id="dollar-identifier",
        ),
        pytest.param("SELECT 'drop this update' AS note", id="literal"),
        pytest.param('SELECT "update", "delete" FROM t', id="quoted-identifiers"),
        pytest.param("SELECT 1 -- drop later\n/* alter\nnothing */", id="comments"),
        pytest.param("SELECT $$delete$$, $t$grant$t$", id="dollar-literals"),
        pytest.param("SELECT 'in () (' FROM t", id="structure-inside-literal"),
        pytest.param("SELECT * FROM t WHERE a IN ('x', 'y') AND b IN ('z')", id="literal-in-list"),
        pytest.param("SELECT * FROM t WHERE a ~ '\\d+'", id="regex-backslash"),
    ],
)
def test_accepts_read_only_analytics(sql: str) -> None:
    assert validate_sql_syntax(sql) is None


@pytest.mark.parametrize(
    ("length", "max_length", "fragment"),
    [
        pytest.param(20, 20, None, id="at-cap"),
        pytest.param(21, 20, "exceeds the limit", id="over-cap"),
        pytest.param(DEFAULT_MAX_SQL_LENGTH, None, None, id="at-default"),
        pytest.param(DEFAULT_MAX_SQL_LENGTH + 1, None, "exceeds the limit", id="over-default"),
        pytest.param(8, 0, "must be positive", id="zero-cap"),
        pytest.param(8, -1, "must be positive", id="negative-cap"),
    ],
)
def test_query_length_cap(length: int, max_length: int | None, fragment: str | None) -> None:
    sql = "SELECT 1".ljust(length)
    error = (
        validate_sql_syntax(sql)
        if max_length is None
        else validate_sql_syntax(sql, max_length=max_length)
    )
    if fragment is None:
        assert error is None
    else:
        assert error is not None
        assert fragment in error


@pytest.mark.parametrize(
    ("row_count", "width", "kept"),
    [
        pytest.param(0, 1, 0, id="no-rows"),
        pytest.param(3, 10, 3, id="all-fit"),
        # Each row serializes to 1000 chars; with separators only three fit in 4000.
        pytest.param(10, 991, 3, id="whole-row-prefix"),
        # The envelope and one row's JSON add 58 chars around the value.
        pytest.param(1, 3942, 1, id="exactly-at-budget"),
        pytest.param(1, 3943, 0, id="one-over-budget"),
        pytest.param(1, 5000, 0, id="single-oversized-row"),
    ],
)
def test_data_context_bounds_whole_rows(row_count: int, width: int, kept: int) -> None:
    rows: list[dict[str, object]] = [{"v": "x" * width} for _ in range(row_count)]
    context = build_data_context("q", ["v"], rows, rows, "All", {})
    data_json = context.split("Data (All): ", 1)[1]
    assert len(data_json) <= 4000
    payload = json_loads(data_json)
    assert payload == {"total_rows": row_count, "truncated": kept < row_count, "rows": rows[:kept]}


@pytest.fixture(autouse=True)
def stub_provider_candidates(monkeypatch: pytest.MonkeyPatch) -> None:
    """Provider credentials are external; the injected invoker ignores candidates."""

    def resolve(*args: object, **kwargs: object) -> tuple[()]:
        del args, kwargs
        return ()

    monkeypatch.setattr(model_registry, "resolve_llm_candidates", resolve)


async def _run_visualizer(mode: str, rows: list[dict[str, object]], reply: str) -> StateUpdate:
    """Run the public visualizer node with a fake model boundary."""

    async def invoke(
        model: object,
        messages: Sequence[BaseMessage],
        *,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> tuple[AIMessage, TokenUsageDict]:
        del model, config, kwargs
        is_table = mode == "single" or messages[0].content == (
            "report" if mode == "report" else "table"
        )
        return AIMessage(content=reply if is_table else '{"components": []}'), {}

    node = make_visualizer_node(
        visualizer_prompt="table" if mode == "single" else None,
        visualizer_sub_prompts=(
            {"report": "report", "table": "table"} if mode in ("parallel", "report") else None
        ),
        default_model_key=None,
        invoke_model_fn=invoke,
    )
    state: GraphState = make_state()
    state["final_output"] = {"rows": rows, "columns": ["n"]}
    return await node(state, {})


def _message_payload(update: StateUpdate) -> dict[str, object]:
    messages = update.get("messages")
    assert is_object_list(messages)
    message = messages[0]
    assert isinstance(message, AIMessage)
    assert isinstance(message.content, str)
    assert len(message.content) <= 2000
    payload = json_loads(message.content)
    assert is_object_dict(payload)
    return dict(payload)


@pytest.mark.parametrize(
    ("mode", "row_count"),
    [
        (mode, count)
        for mode in ("single", "parallel", "report", "fallback")
        for count in (0, 200, 250)
        # The table sub-prompt is not dispatched for an empty result.
        if (mode, count) != ("parallel", 0)
    ],
)
@pytest.mark.asyncio
async def test_visualizer_table_states_row_truncation(mode: str, row_count: int) -> None:
    rows: list[dict[str, object]] = [{"n": index} for index in range(row_count)]
    update = await _run_visualizer(mode, rows, '{"components": [{"type": "table"}]}')

    components = update.get("components")
    assert is_object_list(components)
    table = components[0]
    assert is_object_dict(table)
    assert table["rows"] == rows[:200]
    assert table["total_rows"] == row_count
    assert table["truncated"] is (row_count > 200)


@pytest.mark.parametrize(
    ("contents", "truncated", "kept"),
    [
        pytest.param(["short"], False, ["short"], id="fits"),
        pytest.param(["a" * 3000, "tail"], True, ["a" * 500, "tail"], id="clipped-text"),
        pytest.param(["b" * 600] * 5, True, ["b" * 500] * 3, id="whole-component-prefix"),
    ],
)
@pytest.mark.asyncio
async def test_visualizer_message_is_bounded_valid_json(
    contents: list[str], truncated: bool, kept: list[str]
) -> None:
    components = [{"type": "text", "content": content} for content in contents]
    reply = json_dumps({"components": components})
    update = await _run_visualizer("single", [{"n": 1}], reply)

    payload = _message_payload(update)
    assert payload["truncated"] is truncated
    assert payload["components"] == [{"type": "text", "content": content} for content in kept]
    assert payload.get("total_components") == (len(contents) if truncated else None)
    assert update.get("final_output") == {"components": components}


@pytest.mark.asyncio
async def test_visualizer_message_survives_single_oversized_component() -> None:
    # Control characters expand sixfold when escaped, so clipped text still overflows.
    component = {"type": "text", "content": "\x01" * 500}
    update = await _run_visualizer("single", [], json_dumps({"components": [component]}))

    assert _message_payload(update) == {
        "components": [],
        "total_components": 1,
        "truncated": True,
    }


class _EncodeProbe:
    """A SQL cell value that records whether serialization ever reached it."""

    encoded = False

    def __str__(self) -> str:
        self.encoded = True
        return "probe"


@pytest.mark.asyncio
async def test_visualizer_never_serializes_the_oversized_message() -> None:
    probe = _EncodeProbe()
    rows: list[dict[str, object]] = [{"n": index, "pad": "x" * 500} for index in range(60)]
    rows[-1]["pad"] = probe

    update = await _run_visualizer("single", rows, '{"components": [{"type": "table"}]}')

    assert _message_payload(update)["truncated"] is True
    assert probe.encoded is False
