"""Canonical public BrainSynapse query-row contract."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import NoReturn
from uuid import UUID

from contextunity.core.types import JsonDict, is_json_dict

from contextunity.brain.core.exceptions import SynapseDataContractError

SYNAPSE_QUERY_FIELDS: tuple[str, ...] = (
    "id",
    "agent_id",
    "graph_name",
    "graph_run_id",
    "node_id",
    "node_name",
    "action_type",
    "action_data",
    "action_data_ref",
    "context_summary",
    "thought_trace_ref",
    "content_hash",
    "client_id",
    "node_role",
    "fault_class",
    "status",
    "q_action",
    "q_hypothesis",
    "q_relevance",
    "q_composite",
    "scope_path",
    "metadata",
    "created_at",
    "updated_at",
)
SYNAPSE_RECORD_FIELDS: tuple[str, ...] = (
    "id",
    "agent_id",
    "action_type",
    "node_role",
    "status",
    "q_action",
    "q_hypothesis",
    "q_relevance",
    "q_composite",
    "scope_path",
    "metadata",
    "created_at",
    "updated_at",
)
SYNAPSE_UPDATE_FIELDS: tuple[str, ...] = (
    "id",
    "q_action",
    "q_hypothesis",
    "q_relevance",
    "q_composite",
    "updated_at",
)


def _reject(message: str) -> NoReturn:
    raise SynapseDataContractError(f"Persisted BrainSynapse {message}")


def _require_keys(row: Mapping[str, object], fields: Sequence[str]) -> None:
    if set(row) != set(fields):
        _reject("row has an invalid key set")


def _require_uuid(row: Mapping[str, object], field_name: str) -> str:
    value = row[field_name]
    if not isinstance(value, str):
        _reject(f"{field_name} must be a UUID string")
    try:
        _ = UUID(value)
    except ValueError as exc:
        raise SynapseDataContractError(
            f"Persisted BrainSynapse {field_name} must be a UUID string"
        ) from exc
    return value


def _require_str(row: Mapping[str, object], field_name: str) -> str:
    value = row[field_name]
    if not isinstance(value, str):
        _reject(f"{field_name} must be a string")
    return value


def _require_optional_str(row: Mapping[str, object], field_name: str) -> str | None:
    value = row[field_name]
    if value is not None and not isinstance(value, str):
        _reject(f"{field_name} must be a string or null")
    return value


def _require_json_object(row: Mapping[str, object], field_name: str) -> JsonDict:
    value = row[field_name]
    if not is_json_dict(value):
        _reject(f"{field_name} must be a JSON object")
    return value


def require_finite_q(value: object, field_name: str) -> float:
    """Return one persisted Q-value or reject a non-finite durable cell."""
    if isinstance(value, bool) or not isinstance(value, float):
        _reject(f"{field_name} must be a finite Q-value")
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        _reject(f"{field_name} must be a finite Q-value")
    return value


def require_persisted_q_triplet(
    q_action: object, q_hypothesis: object, q_relevance: object
) -> dict[str, float]:
    """Return the three persisted Q inputs or reject a malformed durable row."""
    return {
        "q_action": require_finite_q(q_action, "q_action"),
        "q_hypothesis": require_finite_q(q_hypothesis, "q_hypothesis"),
        "q_relevance": require_finite_q(q_relevance, "q_relevance"),
    }


def _require_q(row: Mapping[str, object], field_name: str) -> float:
    return require_finite_q(row[field_name], field_name)


def _require_timestamp(row: Mapping[str, object], field_name: str) -> str:
    value = _require_str(row, field_name)
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise SynapseDataContractError(
            f"Persisted BrainSynapse {field_name} must be an offset timestamp"
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        _reject(f"{field_name} must be an offset timestamp")
    return value


def _validated_q_fields(row: Mapping[str, object]) -> JsonDict:
    return {
        "q_action": _require_q(row, "q_action"),
        "q_hypothesis": _require_q(row, "q_hypothesis"),
        "q_relevance": _require_q(row, "q_relevance"),
        "q_composite": _require_q(row, "q_composite"),
    }


def validate_synapse_query_row(row: Mapping[str, object]) -> JsonDict:
    """Return one closed public row or reject a malformed durable projection."""
    _require_keys(row, SYNAPSE_QUERY_FIELDS)
    return {
        "id": _require_uuid(row, "id"),
        "agent_id": _require_str(row, "agent_id"),
        "graph_name": _require_optional_str(row, "graph_name"),
        "graph_run_id": _require_optional_str(row, "graph_run_id"),
        "node_id": _require_optional_str(row, "node_id"),
        "node_name": _require_optional_str(row, "node_name"),
        "action_type": _require_str(row, "action_type"),
        "action_data": _require_json_object(row, "action_data"),
        "action_data_ref": _require_optional_str(row, "action_data_ref"),
        "context_summary": _require_optional_str(row, "context_summary"),
        "thought_trace_ref": _require_optional_str(row, "thought_trace_ref"),
        "content_hash": _require_optional_str(row, "content_hash"),
        "client_id": _require_optional_str(row, "client_id"),
        "node_role": _require_str(row, "node_role"),
        "fault_class": _require_optional_str(row, "fault_class"),
        "status": _require_str(row, "status"),
        **_validated_q_fields(row),
        "scope_path": _require_optional_str(row, "scope_path"),
        "metadata": _require_json_object(row, "metadata"),
        "created_at": _require_timestamp(row, "created_at"),
        "updated_at": _require_timestamp(row, "updated_at"),
    }


def validate_synapse_record_result(row: Mapping[str, object]) -> JsonDict:
    """Return the closed RecordSynapse receipt or reject malformed durable output."""
    _require_keys(row, SYNAPSE_RECORD_FIELDS)
    return {
        "id": _require_uuid(row, "id"),
        "agent_id": _require_str(row, "agent_id"),
        "action_type": _require_str(row, "action_type"),
        "node_role": _require_str(row, "node_role"),
        "status": _require_str(row, "status"),
        **_validated_q_fields(row),
        "scope_path": _require_optional_str(row, "scope_path"),
        "metadata": _require_json_object(row, "metadata"),
        "created_at": _require_timestamp(row, "created_at"),
        "updated_at": _require_timestamp(row, "updated_at"),
    }


def validate_synapse_update_result(row: Mapping[str, object]) -> JsonDict:
    """Return the closed UpdateSynapseQ receipt or reject malformed durable output."""
    _require_keys(row, SYNAPSE_UPDATE_FIELDS)
    return {
        "id": _require_uuid(row, "id"),
        **_validated_q_fields(row),
        "updated_at": _require_timestamp(row, "updated_at"),
    }


__all__ = (
    "SYNAPSE_QUERY_FIELDS",
    "SYNAPSE_RECORD_FIELDS",
    "SYNAPSE_UPDATE_FIELDS",
    "require_finite_q",
    "require_persisted_q_triplet",
    "validate_synapse_query_row",
    "validate_synapse_record_result",
    "validate_synapse_update_result",
)
