"""Tests for the protobuf Struct image used by federated delivery digests."""

from __future__ import annotations

import math

import pytest
from contextunity.core.parsing import json_dumps
from contextunity.core.sdk.streaming.delivery import project_struct_json_object
from contextunity.core.types import JsonDict

pytestmark = pytest.mark.unit


def test_struct_projection_is_idempotent_and_does_not_mutate_input() -> None:
    source: JsonDict = {
        "nested": {"enabled": True, "count": 2, "nothing": None},
        "values": ["value", 1.25, -0.0, -(2**53), 2**53],
    }
    before = {
        "nested": {"enabled": True, "count": 2, "nothing": None},
        "values": ["value", 1.25, -0.0, -(2**53), 2**53],
    }

    image = project_struct_json_object(source)

    assert source == before
    assert image == {
        "nested": {"enabled": True, "count": 2.0, "nothing": None},
        "values": ["value", 1.25, -0.0, -(2**53), 2**53],
    }
    projected_values = image["values"]
    assert isinstance(projected_values, list)
    negative_zero = projected_values[2]
    assert isinstance(negative_zero, float)
    assert math.copysign(1.0, negative_zero) == -1.0
    assert project_struct_json_object(image) == image
    projected_nested = image["nested"]
    assert isinstance(projected_nested, dict)
    projected_nested["enabled"] = False
    source_nested = source["nested"]
    assert isinstance(source_nested, dict)
    assert source_nested["enabled"] is True


def test_projection_uses_the_same_sorted_json_image_for_key_order_variants() -> None:
    first = project_struct_json_object({"z": 1, "a": {"y": 2, "b": True}})
    second = project_struct_json_object({"a": {"b": True, "y": 2}, "z": 1})

    assert json_dumps(first, sort_keys=True) == json_dumps(second, sort_keys=True)


@pytest.mark.parametrize("value", [2**53 + 1, -(2**53) - 1, {"nested": [0, 2**53 + 1]}])
def test_projection_rejects_integers_outside_exact_struct_range(value: object) -> None:
    with pytest.raises(ValueError, match="exact protobuf Struct range"):
        project_struct_json_object({"value": value})


@pytest.mark.parametrize("value", [[], None, "value", {"value": object()}])
def test_projection_rejects_non_object_and_non_json_values(value: object) -> None:
    with pytest.raises(ValueError, match="finite JSON object"):
        project_struct_json_object(value)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_projection_rejects_non_finite_numbers(value: float) -> None:
    with pytest.raises(ValueError, match="finite JSON object"):
        project_struct_json_object({"value": value})


def test_projection_keeps_booleans_separate_from_integer_validation() -> None:
    assert project_struct_json_object({"false": False, "true": True}) == {
        "false": False,
        "true": True,
    }
