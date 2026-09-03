"""Code Map impact profile classification parity."""

from __future__ import annotations

from pathlib import Path

import pytest
from support.code_map_parity import _connection

from contextunity.forge.workspace.code_map import index_builder, index_queries
from contextunity.forge.workspace.code_map.index_query_relations import require_json_objects
from contextunity.forge.workspace.code_map.index_types import JsonObject, JsonValue
from contextunity.forge.workspace.exceptions import LocalEvidenceInvalidArgumentError


def _object(value: JsonValue) -> JsonObject:
    assert isinstance(value, dict)
    return value


def _objects(value: JsonValue) -> list[JsonObject]:
    return require_json_objects(value, field="Code Map result")


def _string(value: JsonValue) -> str:
    assert isinstance(value, str)
    return value


def _strings(value: JsonValue) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def test_impact_profiles_classify_contextunity_boundaries(full_repo: tuple[Path, Path]) -> None:
    root, database = full_repo
    index_builder.build(root, database)
    with _connection(database) as connection:
        security = index_queries.impact(connection, "permission:brain:read", profile="security")
        function_security = index_queries.impact(connection, "function:Ping", profile="security")
        config = index_queries.impact(connection, "config:STRICT_GATE", profile="config")
        function_config = index_queries.impact(connection, "function:Ping", profile="config")
        contract = index_queries.impact(connection, "rpc:Ping", profile="contract")
        function_contract = index_queries.impact(connection, "function:do_ping", profile="contract")
        with pytest.raises(LocalEvidenceInvalidArgumentError, match="unsupported impact profile"):
            index_queries.impact(connection, "rpc:Ping", profile="unknown")
    security_analysis = _object(security["analysis"])
    function_security_analysis = _object(function_security["analysis"])
    config_analysis = _object(config["analysis"])
    function_config_analysis = _object(function_config["analysis"])
    contract_analysis = _object(contract["analysis"])
    function_contract_analysis = _object(function_contract["analysis"])
    assert _string(security_analysis["risk_level"]) == "high" and "security" in _strings(
        security_analysis["affected_categories"]
    )
    assert "authorization-fail-paths" in _strings(security_analysis["recommended_gates"])
    assert _string(_objects(function_security_analysis["evidence"])[0]["kind"]) == "uses_permission"
    assert _string(config_analysis["risk_level"]) == "medium" and "config-resolution" in _strings(
        config_analysis["recommended_gates"]
    )
    assert _string(_objects(function_config_analysis["evidence"])[0]["kind"]) == "reads_config"
    assert _string(contract_analysis["risk_level"]) == "high" and "rpc-contract-parity" in _strings(
        contract_analysis["recommended_gates"]
    )
    assert _string(_objects(function_contract_analysis["evidence"])[0]["kind"]) == "calls_rpc"
