"""Typed generation options across the Router protobuf Struct boundary."""

from __future__ import annotations

from typing import cast

import pytest
from langchain_core.messages import HumanMessage

from contextunity.router.cortex.compiler.platform_tools.generate import (
    parse_generic_generation_input,
)
from contextunity.router.cortex.types import GraphState


def _state(max_tokens: object) -> GraphState:
    """Build the generic generation state with one provider-neutral chat message."""
    return cast(
        GraphState,
        {
            "messages": [HumanMessage(content="Question")],
            "dynamic": {
                "generation": {
                    "system": "Answer the question.",
                    "model": "openai/gpt-test",
                    "temperature": 0.2,
                    "max_tokens": max_tokens,
                }
            },
        },
    )


@pytest.mark.parametrize(
    ("max_tokens", "expected"),
    [
        (321, 321),
        (321.0, 321),
        (True, None),
        (321.5, None),
        (float("nan"), None),
        (float("inf"), None),
        (float(2**53), None),
        (0.0, None),
        (128001.0, None),
    ],
)
def test_generic_generation_accepts_only_exact_bounded_integer_token_counts(
    max_tokens: object,
    expected: int | None,
) -> None:
    """Normalize exact Struct floats while rejecting booleans and invalid bounds."""
    if expected is None:
        with pytest.raises(ValueError, match="max_tokens must be an integer"):
            parse_generic_generation_input(_state(max_tokens))
        return

    assert parse_generic_generation_input(_state(max_tokens))[3] == expected


pytestmark = pytest.mark.ordinary
