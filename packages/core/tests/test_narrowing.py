"""Public-seam tests for ``contextunity.core.narrowing`` helpers."""

from __future__ import annotations

import asyncio
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

import pytest
from contextunity.core.narrowing import (
    as_float,
    as_int,
    as_json_dict,
    as_json_dict_list,
    as_json_dict_map,
    as_str,
    as_str_list,
    await_object,
    is_heterogeneous_tuple,
    json_dict_list_as_json,
    object_attr,
    optional_str_field,
    related_name,
    str_list_as_json,
    tuple_item_at,
    tuple_len,
)
from contextunity.core.types import JsonDict

pytestmark = pytest.mark.unit


def test_as_str() -> None:
    assert as_str("x") == "x"
    assert as_str(1) == ""
    assert as_str(1, default="fallback") == "fallback"
    assert as_str(None, default="absent") == "absent"


def test_as_int() -> None:
    assert as_int(42) == 42
    assert as_int(Decimal("42")) == 42
    assert as_int("10") == 10
    assert as_int(3.9) == 3
    assert as_int("abc", default=99) == 99
    assert as_int(True, default=0) == 0
    assert as_int(False, default=7) == 7
    assert as_int(None) == 0
    assert as_int("") == 0
    assert as_int(Decimal("NaN"), default=7) == 7
    assert as_int(Decimal("Infinity"), default=7) == 7


def test_as_float() -> None:
    assert as_float(1.5) == 1.5
    assert as_float(Decimal("1.5")) == 1.5
    assert as_float(2) == 2.0
    assert as_float("2.5") == 2.5
    assert as_float(True, default=0.0) == 0.0
    assert as_float("abc") == 0.0
    assert as_float(None, default=1.25) == 1.25
    assert as_float(Decimal("NaN"), default=1.25) == 1.25
    assert as_float(Decimal("Infinity"), default=1.25) == 1.25


def test_as_json_dict_rejects_non_json() -> None:
    accepted: JsonDict = {"a": 1}
    assert as_json_dict(accepted) == {"a": 1}
    assert as_json_dict(datetime(2020, 1, 1)) == {}
    assert as_json_dict(["not", "a", "dict"]) == {}
    assert as_json_dict({"nested": datetime(2020, 1, 1)}) == {}


def test_as_json_dict_list() -> None:
    mixed: list[object] = [{"a": 1}, "x", {"bad": datetime(2020, 1, 1)}]
    assert as_json_dict_list(mixed) == [{"a": 1}]
    assert as_json_dict_list(None) == []
    assert as_json_dict_list({"a": 1}) == []


def test_as_json_dict_map() -> None:
    mapped = as_json_dict_map({"a": {"x": 1}, "b": "nope"})
    assert mapped == {"a": {"x": 1}}
    assert as_json_dict_map(["not-a-map"]) == {}
    assert as_json_dict_map({"nested": datetime(2020, 1, 1)}) == {}


def test_as_str_list() -> None:
    mixed: list[object] = ["a", 1]
    assert as_str_list(mixed) == ["a", "1"]
    assert as_str_list(None) == []
    assert as_str_list({"a": 1}) == []
    assert as_str_list([True]) == ["True"]


def test_optional_str_field() -> None:
    assert optional_str_field({"k": "v"}, "k") == "v"
    assert optional_str_field({"k": 1}, "k") is None
    assert optional_str_field({"k": "v"}, "missing") is None
    assert optional_str_field("not-a-dict", "k") is None
    assert optional_str_field({"nested": datetime(2020, 1, 1)}, "k") is None


def test_json_list_packers() -> None:
    labels = ["a", "b"]
    packed_labels = str_list_as_json(labels)
    assert packed_labels == ["a", "b"]
    labels.append("mutated")
    assert packed_labels == ["a", "b"]

    rows: list[JsonDict] = [{"id": "1"}]
    packed_rows = json_dict_list_as_json(rows)
    assert packed_rows == [{"id": "1"}]
    rows.append({"id": "2"})
    assert packed_rows == [{"id": "1"}]


def test_object_attr() -> None:
    row = SimpleNamespace(title="widget")
    assert object_attr(row, "title") == "widget"
    with pytest.raises(AttributeError):
        object_attr(row, "missing")


def test_related_name() -> None:
    product = SimpleNamespace(brand=SimpleNamespace(name="Acme"), empty=None)
    assert related_name(product, "brand") == "Acme"
    assert related_name(product, "empty") == ""
    assert related_name(SimpleNamespace(brand=SimpleNamespace(name=9)), "brand") == ""
    with pytest.raises(AttributeError):
        related_name(SimpleNamespace(), "brand")


def test_tuple_row_cells() -> None:
    row = (1, "sku", 2.5)
    assert is_heterogeneous_tuple(row) is True
    assert is_heterogeneous_tuple([1, "sku"]) is False
    assert tuple_len(row) == 3
    assert tuple_len([1, "sku"]) == 0
    assert tuple_item_at(row, 1) == "sku"
    assert tuple_item_at(row, 9) == ""
    assert tuple_item_at([1, "sku"], 0, default=None) is None


def test_await_object() -> None:
    async def _ready() -> str:
        return "ok"

    async def _run() -> None:
        assert await await_object(_ready()) == "ok"
        assert await await_object("plain") == "plain"

    asyncio.run(_run())
