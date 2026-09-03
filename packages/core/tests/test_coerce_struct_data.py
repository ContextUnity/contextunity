"""Tests for ``coerce_struct_data`` boundary normalization."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.sdk.types import coerce_struct_data
from contextunity.core.types import JsonValue


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        pytest.param(None, None, id="none"),
        pytest.param(True, True, id="bool"),
        pytest.param("ready", "ready", id="string"),
        pytest.param(3, 3, id="integer"),
        pytest.param(1.5, 1.5, id="float"),
        pytest.param([("draft",)], [["draft"]], id="list-recursion"),
        pytest.param(Path("opaque"), "opaque", id="unsupported"),
    ],
)
def test_coerce_struct_data_preserves_json_values_and_stringifies_unsupported_input(
    value: object, expected: JsonValue
) -> None:
    assert coerce_struct_data(value) == expected


def test_coerce_struct_data_normalizes_nested_containers_at_json_boundary() -> None:
    value = {
        7: frozenset({"z", "y"}),
        "tags": {"b", "a", 1},
        "steps": ("draft", {"rank": 2}),
    }

    assert coerce_struct_data(value) == {
        "7": ["y", "z"],
        "tags": [1, "a", "b"],
        "steps": ["draft", {"rank": 2}],
    }


pytestmark = __import__("pytest").mark.unit
