"""Tests for trusted registration metadata in the Router runtime projection."""

from __future__ import annotations

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import ContextUnitPayload, JsonDict

from contextunity.router.service.registration_projection import (
    registered_project_config_from_bundle,
    registered_project_config_from_persisted,
)

REGISTRATION_HASH = "d" * 64


def test_fresh_projection_preserves_trusted_registration_hash() -> None:
    bundle: ContextUnitPayload = {"project_id": "project-1"}
    graph_map: JsonDict = {}

    config = registered_project_config_from_bundle(
        bundle,
        graph_map,
        registration_hash=REGISTRATION_HASH,
    )

    assert config.get("registration_hash") == REGISTRATION_HASH


def test_persisted_projection_restores_embedded_registration_hash() -> None:
    payload: dict[str, object] = {
        "project_id": "project-1",
        "__registration_hash": REGISTRATION_HASH,
    }
    graph_map: JsonDict = {}

    config = registered_project_config_from_persisted(payload, graph_map)

    assert config.get("registration_hash") == REGISTRATION_HASH


def test_persisted_projection_allows_absent_optional_registration_hash() -> None:
    payload: dict[str, object] = {"project_id": "project-1"}
    graph_map: JsonDict = {}

    config = registered_project_config_from_persisted(payload, graph_map)

    assert "registration_hash" not in config


@pytest.mark.parametrize("registration_hash", ["not-a-digest", 7])
def test_persisted_projection_rejects_malformed_present_registration_hash(
    registration_hash: object,
) -> None:
    payload: dict[str, object] = {
        "project_id": "project-1",
        "__registration_hash": registration_hash,
    }

    with pytest.raises(ConfigurationError, match="[Rr]egistration hash"):
        registered_project_config_from_persisted(payload, {})


pytestmark = pytest.mark.ordinary
