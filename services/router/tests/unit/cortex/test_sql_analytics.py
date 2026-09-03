"""Contract tests for the SQL analytics public helper outputs."""

from __future__ import annotations

from typing import NamedTuple

import pytest

from contextunity.router.cortex.compiler.platform_tools.helpers.sql import (
    TokenUsageDict,
    acc_tokens,
    extract_json,
    validate_sql_syntax,
)
from contextunity.router.cortex.types import GraphState
from contextunity.router.modules.tools.sql import validate_sql

from .node_executor_test_support import make_state


class JsonCase(NamedTuple):
    text: str
    expected: dict[str, object]


class SyntaxCase(NamedTuple):
    sql: str
    error_fragment: str | None


class SqlValidationCase(NamedTuple):
    sql: str
    valid: bool
    sql_fragment: str | None
    error_fragment: str | None


class TokenCase(NamedTuple):
    state: GraphState
    usage: TokenUsageDict
    expected: TokenUsageDict


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(JsonCase('{"key": "value"}', {"key": "value"}), id="plain"),
        pytest.param(
            JsonCase('```json\n{"sql": "SELECT 1"}\n```', {"sql": "SELECT 1"}),
            id="json-fence",
        ),
        pytest.param(JsonCase('```\n{"answer": 42}\n```', {"answer": 42}), id="plain-fence"),
        pytest.param(
            JsonCase(
                'Here is the result:\n{"status": "ok"}\nEnd of output.',
                {"status": "ok"},
            ),
            id="surrounding-text",
        ),
        pytest.param(JsonCase("No JSON here at all", {}), id="no-json"),
        pytest.param(JsonCase("", {}), id="empty"),
        pytest.param(
            JsonCase('{"outer": {"inner": [1, 2, 3]}}', {"outer": {"inner": [1, 2, 3]}}),
            id="nested",
        ),
    ],
)
def test_extract_json(case: JsonCase) -> None:
    assert extract_json(case.text) == case.expected


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(SyntaxCase("SELECT * FROM users WHERE id = 1", None), id="valid-select"),
        pytest.param(SyntaxCase("SELECT * FROM users WHERE id IN ()", "empty IN()"), id="empty-in"),
        pytest.param(
            SyntaxCase("SELECT * FROM (SELECT id FROM users", "Unbalanced"), id="unbalanced"
        ),
        pytest.param(SyntaxCase("SELECT * FROM (SELECT id FROM users)", None), id="balanced"),
    ],
)
def test_validate_sql_syntax(case: SyntaxCase) -> None:
    result = validate_sql_syntax(case.sql)
    if case.error_fragment is None:
        assert result is None
    else:
        assert result is not None
        assert case.error_fragment in result


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(SqlValidationCase("SELECT 1", True, "SELECT 1 LIMIT", None), id="single"),
        pytest.param(
            SqlValidationCase("SELECT 1; SELECT 2", True, "SELECT 2 LIMIT", None),
            id="statement-splitting",
        ),
        pytest.param(
            SqlValidationCase("SELECT STRING_AGG(x, '; ') FROM t", True, "STRING_AGG", None),
            id="single-quote-semicolon",
        ),
        pytest.param(
            SqlValidationCase('SELECT "col;name" FROM t', True, '"col;name"', None),
            id="double-quote-semicolon",
        ),
        pytest.param(
            SqlValidationCase("SELECT 'it''s; here' FROM t", True, "it''s; here", None),
            id="escaped-quote-semicolon",
        ),
        pytest.param(
            SqlValidationCase(
                "SELECT STRING_AGG(x, '; ') FROM t; SELECT 2", True, "SELECT 2 LIMIT", None
            ),
            id="quoted-and-real-separator",
        ),
        pytest.param(
            SqlValidationCase("SELECT * FROM users LIMIT 10", True, "SELECT * FROM users", None),
            id="select",
        ),
        pytest.param(
            SqlValidationCase(
                "WITH cte AS (SELECT 1) SELECT * FROM cte LIMIT 10", True, "WITH cte", None
            ),
            id="cte",
        ),
        pytest.param(
            SqlValidationCase("INSERT INTO users VALUES (1)", False, None, "SELECT or WITH"),
            id="insert-rejected",
        ),
        pytest.param(
            SqlValidationCase(
                "SELECT dp.name, STRING_AGG(DISTINCT mr.error_comment, '; ' "
                "ORDER BY mr.error_comment) FILTER (WHERE mr.error_comment IS NOT NULL) "
                "FROM medical_records mr JOIN departments dp ON mr.department_id = dp.id "
                "GROUP BY dp.name LIMIT 100",
                True,
                "STRING_AGG",
                None,
            ),
            id="string-aggregate",
        ),
    ],
)
def test_validate_sql(case: SqlValidationCase) -> None:
    result = validate_sql(case.sql)
    assert result.get("valid") is case.valid
    if case.sql_fragment is not None:
        sql = result.get("sql")
        assert isinstance(sql, str)
        assert case.sql_fragment in sql
    if case.error_fragment is not None:
        error = result.get("error")
        assert isinstance(error, str)
        assert case.error_fragment in error


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(
            TokenCase(
                make_state(),
                {"input_tokens": 100, "output_tokens": 50, "total_cost": 0.01},
                {"input_tokens": 100, "output_tokens": 50, "total_tokens": 150, "total_cost": 0.01},
            ),
            id="empty",
        ),
        pytest.param(
            TokenCase(
                make_state(
                    _token_usage={"input_tokens": 50, "output_tokens": 25, "total_cost": 0.005}
                ),
                {"input_tokens": 100, "output_tokens": 50, "total_cost": 0.01},
                {
                    "input_tokens": 150,
                    "output_tokens": 75,
                    "total_tokens": 225,
                    "total_cost": 0.015,
                },
            ),
            id="accumulated",
        ),
        pytest.param(
            TokenCase(
                make_state(
                    _token_usage={"input_tokens": 50, "output_tokens": 25, "total_cost": 0.005}
                ),
                {},
                {"input_tokens": 50, "output_tokens": 25, "total_tokens": 75, "total_cost": 0.005},
            ),
            id="empty-usage",
        ),
    ],
)
def test_acc_tokens(case: TokenCase) -> None:
    result = acc_tokens(case.state, case.usage)
    assert result.get("input_tokens") == case.expected.get("input_tokens")
    assert result.get("output_tokens") == case.expected.get("output_tokens")
    assert result.get("total_tokens") == case.expected.get("total_tokens")
    actual_cost = result.get("total_cost")
    expected_cost = case.expected.get("total_cost")
    assert isinstance(actual_cost, float)
    assert isinstance(expected_cost, float)
    assert abs(actual_cost - expected_cost) < 0.000001


pytestmark = pytest.mark.ordinary
