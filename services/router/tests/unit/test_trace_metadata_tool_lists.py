"""Wire metadata extraction retains authorized tool lists."""

from __future__ import annotations

import pytest
from contextunity.core.types import JsonDict

from contextunity.router.service.mixins.execution.metadata_helpers import (
    execution_metadata_from_payload,
)


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (
            {"allowed_tools": ["search", "calc"], "denied_tools": ["delete_user"]},
            ["search", "calc"],
        ),
        ({"allowed_tools": []}, []),
        ({"allowed_tools": ["*", 123, None]}, ["*"]),
    ],
)
def test_execution_metadata_preserves_only_string_allowed_tools(
    payload: JsonDict, expected: list[str]
) -> None:
    metadata = execution_metadata_from_payload(payload)
    assert metadata.get("allowed_tools") == expected


pytestmark = pytest.mark.ordinary
