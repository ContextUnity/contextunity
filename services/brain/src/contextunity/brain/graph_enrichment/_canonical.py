"""Private RFC 8785 serialization for closed graph-enrichment values."""

from __future__ import annotations

import json
from decimal import Decimal
from math import isfinite

from contextunity.core.types import JsonValue


def canonical_json_bytes(value: JsonValue) -> bytes:
    """Serialize a JSON value as RFC 8785 canonical UTF-8 bytes."""

    def serialize_number(number: float) -> str:
        if not isfinite(number):
            raise ValueError("RFC 8785 does not permit non-finite numbers")
        representation = repr(number)
        if representation == "-0.0":
            return "0"
        if "e" not in representation:
            return representation.removesuffix(".0")
        mantissa, exponent_text = representation.split("e")
        exponent = int(exponent_text)
        if -6 <= exponent < 21:
            return format(Decimal(representation), "f")
        return f"{mantissa.removesuffix('.0')}e{exponent:+d}"

    def serialize(item: JsonValue) -> str:
        if item is None:
            return "null"
        if item is True:
            return "true"
        if item is False:
            return "false"
        if isinstance(item, str):
            return json.dumps(item, ensure_ascii=False)
        if isinstance(item, int):
            try:
                number = float(item)
            except OverflowError:
                raise ValueError(
                    "RFC 8785 numbers must be exactly representable as IEEE-754"
                ) from None
            if int(number) != item:
                raise ValueError("RFC 8785 numbers must be exactly representable as IEEE-754")
            return serialize_number(number)
        if isinstance(item, float):
            return serialize_number(item)
        if isinstance(item, list):
            return "[" + ",".join(serialize(child) for child in item) + "]"
        keys = sorted(item, key=lambda key: key.encode("utf-16be"))
        return "{" + ",".join(f"{serialize(key)}:{serialize(item[key])}" for key in keys) + "}"

    return serialize(value).encode("utf-8")
