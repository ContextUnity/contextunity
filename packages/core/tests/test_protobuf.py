"""Tests for the public ContextUnit protobuf encode/decode seam."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from contextunity.core import ContextUnit, CotStep, SecurityScopes, UnitMetrics, contextunit_pb2
from contextunity.core.narrowing import as_json_dict, as_str
from contextunity.core.types import ContextUnitPayload, is_object_list
from google.protobuf.struct_pb2 import Struct
from google.protobuf.timestamp_pb2 import Timestamp


def _restore(unit: ContextUnit) -> ContextUnit:
    return ContextUnit.from_protobuf(unit.to_protobuf(contextunit_pb2))


def _restore_bytes(unit: ContextUnit) -> ContextUnit:
    return ContextUnit.from_protobuf_bytes(
        unit.to_protobuf(contextunit_pb2).SerializeToString(),
        contextunit_pb2,
    )


class TestProtobufConversion:
    """Public ContextUnit.to_protobuf / from_protobuf / from_protobuf_bytes contract."""

    def test_to_protobuf_with_security_scopes(self) -> None:
        unit = ContextUnit(
            security=SecurityScopes(
                read=["read:data", "read:config"],
                write=["write:data"],
            )
        )

        restored = _restore(unit)
        assert list(restored.security.read) == ["read:data", "read:config"]
        assert list(restored.security.write) == ["write:data"]

    def test_to_protobuf_with_metrics(self) -> None:
        unit = ContextUnit(
            metrics=UnitMetrics(
                latency_ms=100,
                cost_usd=0.05,
                tokens_used=1000,
                cost_limit_usd=1.5,
            )
        )

        restored = _restore(unit)
        assert restored.metrics.latency_ms == 100
        assert restored.metrics.cost_usd == 0.05
        assert restored.metrics.tokens_used == 1000
        assert restored.metrics.cost_limit_usd == 1.5

    def test_round_trip_conversion(self) -> None:
        parent = uuid4()
        original = ContextUnit(
            unit_id=uuid4(),
            trace_id=uuid4(),
            parent_unit_id=parent,
            payload={"test": "data", "number": 42},
            modality="text",
            provenance=["sdk:core:protobuf"],
            chain_of_thought=[CotStep(agent="agent1", action="action1", status="completed")],
        )

        restored = _restore_bytes(original)

        assert restored.unit_id == original.unit_id
        assert restored.trace_id == original.trace_id
        assert restored.parent_unit_id == parent
        assert restored.modality == original.modality
        assert restored.provenance == ["sdk:core:protobuf"]
        assert restored.payload.get("test") == "data"
        assert restored.payload.get("number") == 42
        assert len(restored.chain_of_thought) == 1
        assert restored.chain_of_thought[0].agent == "agent1"
        assert restored.chain_of_thought[0].action == "action1"
        assert restored.chain_of_thought[0].status == "completed"

    @pytest.mark.parametrize("modality", ("audio", "image", "spatial"))
    def test_round_trip_preserves_non_text_modality(self, modality: str) -> None:
        original = ContextUnit(
            unit_id=uuid4(),
            trace_id=uuid4(),
            modality=modality,
            payload={"chunk": "hello"},
        )

        assert _restore(original).modality == modality

    def test_from_protobuf_preserves_epoch_created_at(self) -> None:
        created_at = Timestamp()
        created_at.FromDatetime(datetime(1970, 1, 1, tzinfo=timezone.utc))

        unit_pb = contextunit_pb2.ContextUnit(
            unit_id=str(uuid4()),
            trace_id=str(uuid4()),
            modality=contextunit_pb2.TEXT,
            payload=Struct(),
            created_at=created_at,
        )

        restored = ContextUnit.from_protobuf(unit_pb)

        assert restored.created_at == datetime(1970, 1, 1, tzinfo=timezone.utc)

    def test_to_protobuf_empty_payload(self) -> None:
        restored = _restore(ContextUnit(payload={}))
        assert restored.payload == {}

    def test_to_protobuf_nested_payload(self) -> None:
        unit = ContextUnit(
            payload={
                "nested": {"key": "value", "number": 123},
                "list": [1, 2, 3],
            }
        )

        restored = _restore(unit)
        nested = as_json_dict(restored.payload.get("nested"))
        assert nested.get("key") == "value"
        assert nested.get("number") == 123
        items = restored.payload.get("list")
        assert is_object_list(items)
        assert items == [1, 2, 3]

    def test_to_protobuf_payload_with_none_values(self) -> None:
        unit = ContextUnit(
            payload={
                "tenant_id": "default",
                "user_id": None,
                "agent_id": None,
                "nested": {"key": None, "list_with_none": [1, None, "text"]},
                "metadata": {
                    "deep": {"value": None},
                },
            }
        )
        restored = _restore(unit)
        assert restored.payload["tenant_id"] == "default"
        assert restored.payload["user_id"] is None
        assert restored.payload["agent_id"] is None
        nested = as_json_dict(restored.payload.get("nested"))
        assert nested.get("key") is None
        assert nested.get("list_with_none") == [1, None, "text"]
        metadata = as_json_dict(restored.payload.get("metadata"))
        deep = as_json_dict(metadata.get("deep"))
        assert deep.get("value") is None

    def test_to_protobuf_payload_with_non_primitive_types(self) -> None:
        payload: ContextUnitPayload = {
            "uuid_field": uuid4(),
            "datetime_field": datetime.now(timezone.utc),
            "bytes_field": b"binary data",
            "set_field": {"a", "b", "c"},
        }
        restored = _restore(ContextUnit(payload=payload))
        assert isinstance(restored.payload.get("uuid_field"), str)
        assert isinstance(restored.payload.get("datetime_field"), str)
        assert isinstance(restored.payload.get("bytes_field"), str)
        set_field = restored.payload.get("set_field")
        assert is_object_list(set_field)
        assert sorted(as_str(item) for item in set_field) == ["a", "b", "c"]


pytestmark = pytest.mark.unit
